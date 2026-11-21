from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Barrier
import uuid

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.database import SessionLocal, engine
from app.models.models import (
    OrganizationInvitation,
    OrganizationMembership,
    User,
)
from main import app
from tests.org_helpers import (
    isolated_migration_schema,
    provision_owner_organization,
    unique_email,
)


client = TestClient(app)
PASSWORD = "OrgT6-Strong-Password-123!"


def register_account(email: str) -> str:
    resp = client.post("/auth/register", json={"email": email, "password": PASSWORD})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def register_org_owner(email: str, org_name: str | None = None) -> tuple[str, int, dict[str, str]]:
    token = register_account(email)
    org_id = provision_owner_organization(email, name=org_name)
    return token, org_id, {"Authorization": f"Bearer {token}", "X-Organization-ID": str(org_id)}


def invite_and_join(owner_headers: dict[str, str], org_id: int, email: str, role: str) -> dict[str, str]:
    inv = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": email, "role": role},
        headers=owner_headers,
    )
    assert inv.status_code == 201, inv.text
    token = register_account(email)
    acc = client.post(
        "/organizations/invitations/accept",
        json={"token": inv.json()["token"]},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert acc.status_code == 200, acc.text
    return {"Authorization": f"Bearer {token}", "X-Organization-ID": str(org_id)}


# ---------------------------------------------------------------------------
# A. Revocation tests
# ---------------------------------------------------------------------------


def test_revocation_authorization_cross_org_isolation_and_durable_history():
    _, org_id, owner = register_org_owner(unique_email("t6_rev_owner"), "Revoke Org")
    admin = invite_and_join(owner, org_id, unique_email("t6_rev_admin"), "admin")
    recruiter = invite_and_join(owner, org_id, unique_email("t6_rev_recruiter"), "recruiter")
    viewer = invite_and_join(owner, org_id, unique_email("t6_rev_viewer"), "viewer")
    _, other_org_id, other_owner = register_org_owner(unique_email("t6_rev_other_owner"), "Other Org")
    non_member_token = register_account(unique_email("t6_rev_nonmember"))

    invitee_email = unique_email("t6_rev_target")
    inv = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": invitee_email, "role": "recruiter"},
        headers=owner,
    )
    assert inv.status_code == 201, inv.text
    inv_id = inv.json()["id"]
    raw_token = inv.json()["token"]

    # Unauthorized & forbidden callers cannot revoke
    url = f"/organizations/{org_id}/invitations/{inv_id}"
    assert client.delete(url).status_code == 401
    assert client.delete(url, headers=recruiter).status_code == 403
    assert client.delete(url, headers=viewer).status_code == 403
    assert client.delete(url, headers={"Authorization": f"Bearer {non_member_token}"}).status_code == 403
    assert (
        client.delete(
            f"/organizations/{other_org_id}/invitations/{inv_id}",
            headers=other_owner,
        ).status_code
        == 404
    )
    assert client.delete(url, headers=other_owner).status_code == 400
    assert (
        client.delete(
            url,
            headers={"Authorization": other_owner["Authorization"]},
        ).status_code
        == 403
    )

    # Admin can revoke a recruiter invitation
    revoked = client.delete(url, headers=admin)
    assert revoked.status_code == 200, revoked.text
    rev_body = revoked.json()
    assert rev_body["id"] == inv_id
    assert rev_body["status"] == "revoked"
    assert rev_body["revoked"] is True
    assert rev_body["revoked_at"]
    assert raw_token not in revoked.text

    # Repeated revocation returns consistent 409 Conflict
    assert client.delete(url, headers=owner).status_code == 409

    # Invitation history is preserved durably in DB (not deleted)
    db = SessionLocal()
    try:
        row = db.get(OrganizationInvitation, inv_id)
        assert row is not None
        assert row.status == "revoked"
        assert row.revoked_at is not None
        assert row.accepted_at is None
    finally:
        db.close()

    # Revoked invitation is hidden from pending listing, cannot be previewed, cannot be accepted
    listed_ids = [item["id"] for item in client.get(f"/organizations/{org_id}/invitations", headers=owner).json()]
    assert inv_id not in listed_ids

    invitee_token = register_account(invitee_email)
    invitee_auth = {"Authorization": f"Bearer {invitee_token}"}
    assert client.post("/organizations/invitations/preview", json={"token": raw_token}, headers=invitee_auth).status_code == 400
    assert client.post("/organizations/invitations/accept", json={"token": raw_token}, headers=invitee_auth).status_code == 400


def test_owner_revokes_admin_invite_and_accepted_or_expired_cannot_be_revoked():
    _, org_id, owner = register_org_owner(unique_email("t6_rev_states_owner"), "States Org")

    # Owner revokes admin invitation
    admin_inv = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": unique_email("t6_admin_inv"), "role": "admin"},
        headers=owner,
    )
    assert admin_inv.status_code == 201
    assert client.delete(f"/organizations/{org_id}/invitations/{admin_inv.json()['id']}", headers=owner).status_code == 200

    # Accepted invitation cannot be revoked (409) and remains accepted
    acc_email = unique_email("t6_acc_no_rev")
    acc_inv = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": acc_email, "role": "viewer"},
        headers=owner,
    )
    assert acc_inv.status_code == 201
    acc_token = register_account(acc_email)
    assert client.post(
        "/organizations/invitations/accept",
        json={"token": acc_inv.json()["token"]},
        headers={"Authorization": f"Bearer {acc_token}"},
    ).status_code == 200
    assert (
        client.delete(
            f"/organizations/{org_id}/invitations/{acc_inv.json()['id']}",
            headers=owner,
        ).status_code
        == 409
    )

    # Expired invitation cannot be revoked as pending (409) and transitions to expired
    exp_inv = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": unique_email("t6_exp_no_rev"), "role": "viewer"},
        headers=owner,
    )
    assert exp_inv.status_code == 201
    exp_id = exp_inv.json()["id"]
    db = SessionLocal()
    try:
        row = db.get(OrganizationInvitation, exp_id)
        row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        db.commit()
    finally:
        db.close()
    assert client.delete(f"/organizations/{org_id}/invitations/{exp_id}", headers=owner).status_code == 409
    db = SessionLocal()
    try:
        row = db.get(OrganizationInvitation, exp_id)
        assert row is not None and row.status == "expired" and row.revoked_at is None
    finally:
        db.close()


# ---------------------------------------------------------------------------
# B. Preview tests
# ---------------------------------------------------------------------------


def test_invitation_preview_valid_read_only_and_rejects_invalid_states():
    _, org_id, owner = register_org_owner(unique_email("t6_prev_owner"), "Preview Acme Corp")
    invitee_email = unique_email("t6_prev_invitee")
    inv = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": invitee_email, "role": "recruiter"},
        headers=owner,
    )
    assert inv.status_code == 201
    inv_id = inv.json()["id"]
    raw_token = inv.json()["token"]

    # Unauthenticated preview is rejected
    assert client.post("/organizations/invitations/preview", json={"token": raw_token}).status_code == 401

    invitee_token = register_account(invitee_email)
    invitee_auth = {"Authorization": f"Bearer {invitee_token}"}

    # Wrong-email user cannot preview someone else's invitation
    wrong_token = register_account(unique_email("t6_prev_wrong"))
    assert (
        client.post(
            "/organizations/invitations/preview",
            json={"token": raw_token},
            headers={"Authorization": f"Bearer {wrong_token}"},
        ).status_code
        == 403
    )

    # Extra fields rejected (extra="forbid")
    assert (
        client.post(
            "/organizations/invitations/preview",
            json={"token": raw_token, "role": "admin"},
            headers=invitee_auth,
        ).status_code
        == 422
    )

    # Valid preview succeeds and exposes only safe invitation metadata
    preview = client.post(
        "/organizations/invitations/preview",
        json={"token": raw_token},
        headers=invitee_auth,
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert set(body.keys()) == {
        "organization_name",
        "organization_status",
        "email",
        "role",
        "expires_at",
        "valid",
    }
    assert body["organization_name"] == "Preview Acme Corp"
    assert body["organization_status"] == "active"
    assert body["email"] == invitee_email
    assert body["role"] == "recruiter"
    assert body["valid"] is True
    assert raw_token not in preview.text
    assert "token_hash" not in preview.text

    # Preview is read-only and did not accept/consume the invitation
    db = SessionLocal()
    try:
        row = db.get(OrganizationInvitation, inv_id)
        assert row.status == "pending" and row.accepted_at is None and row.revoked_at is None
        assert row.token_hash not in preview.text
    finally:
        db.close()
    assert client.get("/auth/me", headers=invitee_auth).json()["organizations"] == []

    # Invalid token preview rejected
    assert (
        client.post(
            "/organizations/invitations/preview",
            json={"token": "x" * 48},
            headers=invitee_auth,
        ).status_code
        == 400
    )

    # After acceptance, preview is rejected (400)
    assert client.post("/organizations/invitations/accept", json={"token": raw_token}, headers=invitee_auth).status_code == 200
    assert client.post("/organizations/invitations/preview", json={"token": raw_token}, headers=invitee_auth).status_code == 400

    # Expired invitation preview is rejected (400) without mutating DB
    exp_email = unique_email("t6_prev_exp")
    exp_inv = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": exp_email, "role": "viewer"},
        headers=owner,
    )
    assert exp_inv.status_code == 201
    db = SessionLocal()
    try:
        exp_row = db.get(OrganizationInvitation, exp_inv.json()["id"])
        exp_row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=30)
        db.commit()
    finally:
        db.close()
    exp_user_token = register_account(exp_email)
    assert (
        client.post(
            "/organizations/invitations/preview",
            json={"token": exp_inv.json()["token"]},
            headers={"Authorization": f"Bearer {exp_user_token}"},
        ).status_code
        == 400
    )


# ---------------------------------------------------------------------------
# C. Uniqueness & concurrency tests
# ---------------------------------------------------------------------------


def test_pending_uniqueness_across_case_orgs_and_terminal_states():
    _, org_a_id, owner_a = register_org_owner(unique_email("t6_uniq_owner_a"), "Org A")
    _, org_b_id, owner_b = register_org_owner(unique_email("t6_uniq_owner_b"), "Org B")
    target = unique_email("t6_uniq_target")

    # First pending invite in Org A succeeds
    first = client.post(
        f"/organizations/{org_a_id}/invitations",
        json={"email": target, "role": "viewer"},
        headers=owner_a,
    )
    assert first.status_code == 201

    # Duplicate mixed-case email in Org A is blocked (409)
    dup = client.post(
        f"/organizations/{org_a_id}/invitations",
        json={"email": target.upper(), "role": "recruiter"},
        headers=owner_a,
    )
    assert dup.status_code == 409

    # Different organization (Org B) can independently invite the same email
    other_org_inv = client.post(
        f"/organizations/{org_b_id}/invitations",
        json={"email": target.upper(), "role": "recruiter"},
        headers=owner_b,
    )
    assert other_org_inv.status_code == 201

    # Revoking first invite in Org A allows a replacement invite
    assert client.delete(f"/organizations/{org_a_id}/invitations/{first.json()['id']}", headers=owner_a).status_code == 200
    second = client.post(
        f"/organizations/{org_a_id}/invitations",
        json={"email": target, "role": "recruiter"},
        headers=owner_a,
    )
    assert second.status_code == 201

    # Expiring second invite in Org A allows a replacement invite (and preserves history)
    db = SessionLocal()
    try:
        second_row = db.get(OrganizationInvitation, second.json()["id"])
        second_row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    finally:
        db.close()
    third = client.post(
        f"/organizations/{org_a_id}/invitations",
        json={"email": target, "role": "viewer"},
        headers=owner_a,
    )
    assert third.status_code == 201

    # Accepted invitation does not block a future invite after the member is removed
    target_token = register_account(target)
    assert client.post(
        "/organizations/invitations/accept",
        json={"token": third.json()["token"]},
        headers={"Authorization": f"Bearer {target_token}"},
    ).status_code == 200
    members = client.get(f"/organizations/{org_a_id}/members", headers=owner_a).json()
    target_membership = next(m for m in members if m["email"] == target)
    assert client.delete(f"/organizations/{org_a_id}/members/{target_membership['id']}", headers=owner_a).status_code == 200

    fourth = client.post(
        f"/organizations/{org_a_id}/invitations",
        json={"email": target, "role": "recruiter"},
        headers=owner_a,
    )
    assert fourth.status_code == 201

    # All 4 historical invitation records exist in DB (revoked, expired, accepted, pending)
    db = SessionLocal()
    try:
        statuses = sorted(
            row.status
            for row in db.query(OrganizationInvitation)
            .filter(
                OrganizationInvitation.organization_id == org_a_id,
                func.lower(OrganizationInvitation.email) == target,
            )
            .all()
        )
        assert statuses == ["accepted", "expired", "pending", "revoked"]
    finally:
        db.close()


def test_concurrent_duplicate_invitation_creation_creates_at_most_one_pending():
    _, org_id, owner = register_org_owner(unique_email("t6_conc_inv_owner"), "Concurrent Inv Org")
    target = unique_email("t6_conc_inv_target")
    variants = [target, target.upper()]
    barrier = Barrier(len(variants))

    def send_invite(email_value: str) -> int:
        with TestClient(app) as local_client:
            barrier.wait(timeout=10)
            resp = local_client.post(
                f"/organizations/{org_id}/invitations",
                json={"email": email_value, "role": "viewer"},
                headers=owner,
            )
            return resp.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(send_invite, variants))

    assert statuses == [201, 409]
    db = SessionLocal()
    try:
        pending_count = (
            db.query(OrganizationInvitation)
            .filter(
                OrganizationInvitation.organization_id == org_id,
                func.lower(OrganizationInvitation.email) == target,
                OrganizationInvitation.status == "pending",
            )
            .count()
        )
        assert pending_count == 1
    finally:
        db.close()


# ---------------------------------------------------------------------------
# D & E. Concurrent acceptance, DB constraints, and migration round-trip
# ---------------------------------------------------------------------------


def test_concurrent_invitation_acceptance_allows_exactly_one_success_and_membership():
    _, org_id, owner = register_org_owner(unique_email("t6_conc_acc_owner"), "Concurrent Accept Org")
    invitee_email = unique_email("t6_conc_acc_user")
    inv = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": invitee_email, "role": "recruiter"},
        headers=owner,
    )
    assert inv.status_code == 201
    raw_token = inv.json()["token"]
    inv_id = inv.json()["id"]

    invitee_token = register_account(invitee_email)
    barrier = Barrier(2)

    def attempt_accept(_: int) -> int:
        with TestClient(app) as local_client:
            barrier.wait(timeout=10)
            resp = local_client.post(
                "/organizations/invitations/accept",
                json={"token": raw_token},
                headers={"Authorization": f"Bearer {invitee_token}"},
            )
            return resp.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(attempt_accept, (0, 1)))

    assert statuses == [200, 400]
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {invitee_token}"}).json()
    assert me["organizations"] == [
        {"id": org_id, "name": "Concurrent Accept Org", "role": "recruiter"}
    ]
    db = SessionLocal()
    try:
        row = db.get(OrganizationInvitation, inv_id)
        assert row.status == "accepted" and row.accepted_at is not None and row.revoked_at is None
        user = db.query(User).filter(func.lower(User.email) == invitee_email).one()
        count = (
            db.query(OrganizationMembership)
            .filter(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == user.id,
            )
            .count()
        )
        assert count == 1
    finally:
        db.close()


def test_database_rejects_contradictory_invitation_states():
    _, org_id, owner = register_org_owner(unique_email("t6_ck_owner"), "Check Constraint Org")
    inv = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": unique_email("t6_ck_target"), "role": "viewer"},
        headers=owner,
    )
    assert inv.status_code == 201
    inv_id = inv.json()["id"]

    # Attempting to set both accepted_at and revoked_at is blocked by ck_org_invitation_state_consistency
    db = SessionLocal()
    try:
        row = db.get(OrganizationInvitation, inv_id)
        now = datetime.now(timezone.utc)
        row.status = "accepted"
        row.accepted_at = now
        row.revoked_at = now
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    finally:
        db.close()


def test_org_t6_migration_downgrade_and_reupgrade_preserves_invitation_history(monkeypatch):
    import hashlib
    from sqlalchemy import text

    with isolated_migration_schema(monkeypatch, "t6_mig") as (
        schema_name,
        alembic_cfg,
        isolated_engine,
    ):
        command.upgrade(alembic_cfg, "f3c8d1e92a14")

        now = datetime.now(timezone.utc)
        pending_id = str(uuid.uuid4())
        revoked_id = str(uuid.uuid4())
        with isolated_engine.begin() as conn:
            uid = conn.execute(
                text(
                    "INSERT INTO users (email, hashed_password, full_name) "
                    "VALUES (:email, :pw, 'Owner') RETURNING id"
                ),
                {"email": f"t6_mig_{schema_name}@example.com", "pw": "$2b$12$" + "a" * 53},
            ).scalar_one()
            oid = conn.execute(
                text("INSERT INTO organizations (name, created_by) VALUES ('Mig Org', :uid) RETURNING id"),
                {"uid": uid},
            ).scalar_one()
            conn.execute(
                text(
                    "INSERT INTO organization_invitations "
                    "(id, organization_id, email, role, status, token_hash, invited_by, created_at, expires_at, accepted_at, revoked_at) "
                    "VALUES (:id, :oid, 'pending@example.com', 'viewer', 'pending', :th, :uid, :now, :exp, NULL, NULL)"
                ),
                {
                    "id": pending_id,
                    "oid": oid,
                    "th": hashlib.sha256(pending_id.encode()).hexdigest(),
                    "uid": uid,
                    "now": now,
                    "exp": now + timedelta(days=7),
                },
            )
            conn.execute(
                text(
                    "INSERT INTO organization_invitations "
                    "(id, organization_id, email, role, status, token_hash, invited_by, created_at, expires_at, accepted_at, revoked_at) "
                    "VALUES (:id, :oid, 'revoked@example.com', 'viewer', 'revoked', :th, :uid, :now, :exp, NULL, :now)"
                ),
                {
                    "id": revoked_id,
                    "oid": oid,
                    "th": hashlib.sha256(revoked_id.encode()).hexdigest(),
                    "uid": uid,
                    "now": now,
                    "exp": now + timedelta(days=7),
                },
            )

        command.downgrade(alembic_cfg, "e7a9c4b21f08")
        isolated_engine.dispose()

        cols_after_down = {
            col["name"]
            for col in inspect(isolated_engine).get_columns("organization_invitations", schema=schema_name)
        }
        assert "status" not in cols_after_down
        assert "revoked_at" not in cols_after_down

        command.upgrade(alembic_cfg, "head")
        isolated_engine.dispose()

        cols_after_up = {
            col["name"]
            for col in inspect(isolated_engine).get_columns("organization_invitations", schema=schema_name)
        }
        assert {"status", "revoked_at"} <= cols_after_up
        indexes = {
            idx["name"]
            for idx in inspect(isolated_engine).get_indexes("organization_invitations", schema=schema_name)
        }
        assert "uq_org_invitation_pending_email" in indexes

        with isolated_engine.connect() as conn:
            statuses = dict(
                conn.execute(text("SELECT id, status FROM organization_invitations")).all()
            )
            assert statuses == {pending_id: "pending"}
            assert revoked_id not in statuses
