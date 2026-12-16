from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from alembic import command
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from app.core.security import create_access_token, hash_password
from app.database import SessionLocal
from app.models.models import Organization, OrganizationMembership, User
from main import app
from tests.org_helpers import (
    DEFAULT_TEST_PASSWORD,
    add_member,
    owner_ids_in_org,
    register_account,
    register_org_owner,
    unique_email,
)


client = TestClient(app)
PASSWORD = DEFAULT_TEST_PASSWORD


# ---------------------------------------------------------------------------
# A. Ownership transfer (success, authorization, validation)
# ---------------------------------------------------------------------------


def test_owner_transfers_ownership_to_admin_and_recruiter_atomically():
    owner_id, owner_token, org_id, owner_headers = register_org_owner(
        unique_email("t7_owner"), "Transfer Org"
    )
    admin_id, _, _, admin_headers = add_member(org_id, unique_email("t7_admin"), "admin")
    recruiter_id, _, _, recruiter_headers = add_member(org_id, unique_email("t7_recruiter"), "recruiter")
    viewer_id, _, _, _ = add_member(org_id, unique_email("t7_viewer"), "viewer")

    # 1. Owner transfers to admin
    resp = client.post(
        f"/organizations/{org_id}/transfer-ownership",
        json={"new_owner_user_id": admin_id},
        headers=owner_headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {
        "organization_id": org_id,
        "previous_owner_user_id": owner_id,
        "previous_owner_role": "admin",
        "new_owner_user_id": admin_id,
        "new_owner_role": "owner",
    }
    assert owner_ids_in_org(org_id) == [admin_id]

    # Other members retain their exact roles and created_by is preserved
    members = {
        m["user_id"]: m["role"]
        for m in client.get(f"/organizations/{org_id}/members", headers=admin_headers).json()
    }
    assert members == {
        owner_id: "admin",
        admin_id: "owner",
        recruiter_id: "recruiter",
        viewer_id: "viewer",
    }
    db = SessionLocal()
    try:
        assert db.get(Organization, org_id).created_by == owner_id
    finally:
        db.close()

    # Former owner (now admin) can no longer transfer ownership
    assert (
        client.post(
            f"/organizations/{org_id}/transfer-ownership",
            json={"new_owner_user_id": recruiter_id},
            headers=owner_headers,
        ).status_code
        == 403
    )

    # 2. New owner transfers to recruiter
    resp2 = client.post(
        f"/organizations/{org_id}/transfer-ownership",
        json={"new_owner_user_id": recruiter_id},
        headers=admin_headers,
    )
    assert resp2.status_code == 200, resp2.text
    assert resp2.json()["new_owner_user_id"] == recruiter_id
    assert resp2.json()["previous_owner_role"] == "admin"
    assert owner_ids_in_org(org_id) == [recruiter_id]

    # New owner (former recruiter) can access organization endpoints and /auth/me reflects owner
    me = client.get("/auth/me", headers={"Authorization": recruiter_headers["Authorization"]}).json()
    assert {"id": org_id, "name": "Transfer Org", "role": "owner", "status": "active"} in me["organizations"]

    # Former original owner (now admin) can leave cleanly
    leave_resp = client.delete(f"/organizations/{org_id}/leave", headers=owner_headers)
    assert leave_resp.status_code == 200, leave_resp.text
    assert leave_resp.json() == {"organization_id": org_id, "left": True}
    assert client.get(f"/organizations/{org_id}/members", headers=owner_headers).status_code == 403
    assert owner_ids_in_org(org_id) == [recruiter_id]


def test_ownership_transfer_authorization_and_target_validation():
    owner_id, _, org_id, owner_headers = register_org_owner(unique_email("t7_auth_owner"), "Auth Org")
    admin_id, _, _, admin_headers = add_member(org_id, unique_email("t7_auth_admin"), "admin")
    recruiter_id, _, _, recruiter_headers = add_member(org_id, unique_email("t7_auth_rec"), "recruiter")
    _, _, _, viewer_headers = add_member(org_id, unique_email("t7_auth_view"), "viewer")
    inactive_id, _, _, _ = add_member(org_id, unique_email("t7_auth_inactive"), "admin", is_active=False)

    # Platform Admin who is NOT a member, and Platform Admin who is only an org admin
    pa_nonmember_email = unique_email("t7_pa_nonmember")
    db = SessionLocal()
    try:
        db.add(
            User(
                email=pa_nonmember_email,
                hashed_password=hash_password(PASSWORD),
                is_active=True,
                is_platform_admin=True,
            )
        )
        db.commit()
    finally:
        db.close()
    pa_nonmember_headers = {
        "Authorization": f"Bearer {create_access_token({'sub': pa_nonmember_email})}",
        "X-Organization-ID": str(org_id),
    }
    _, _, _, pa_admin_headers = add_member(
        org_id, unique_email("t7_pa_org_admin"), "admin", is_platform_admin=True
    )

    non_member_id, non_member_token = register_account(unique_email("t7_non_member"))
    other_org_member_id, _, other_org_id, _ = register_org_owner(
        unique_email("t7_other_org_member"), "Separate Org"
    )

    url = f"/organizations/{org_id}/transfer-ownership"

    # Unauthenticated -> 401
    assert client.post(url, json={"new_owner_user_id": admin_id}).status_code == 401

    # Non-owners (admin, recruiter, viewer, non-member, Platform Admins without owner role) -> 403
    for headers in (
        admin_headers,
        recruiter_headers,
        viewer_headers,
        {"Authorization": f"Bearer {non_member_token}", "X-Organization-ID": str(org_id)},
        pa_nonmember_headers,
        pa_admin_headers,
    ):
        assert client.post(url, json={"new_owner_user_id": recruiter_id}, headers=headers).status_code == 403

    # Target validation failures by current owner
    assert client.post(url, json={"new_owner_user_id": owner_id}, headers=owner_headers).status_code == 400
    assert client.post(url, json={"new_owner_user_id": inactive_id}, headers=owner_headers).status_code == 400
    assert client.post(url, json={"new_owner_user_id": non_member_id}, headers=owner_headers).status_code == 404
    assert client.post(url, json={"new_owner_user_id": other_org_member_id}, headers=owner_headers).status_code == 404
    assert client.post(url, json={"new_owner_user_id": 999_999_999}, headers=owner_headers).status_code == 404
    assert (
        client.post(
            url,
            json={"new_owner_user_id": admin_id, "role": "owner"},
            headers=owner_headers,
        ).status_code
        == 422
    )

    # Ownership remained completely unchanged
    assert owner_ids_in_org(org_id) == [owner_id]
    assert owner_ids_in_org(other_org_id) == [other_org_member_id]


# ---------------------------------------------------------------------------
# B. Departure and owner-removal hardening
# ---------------------------------------------------------------------------


def test_non_owner_departure_owner_protection_and_cross_org_isolation():
    owner_id, owner_token, org_id, owner_headers = register_org_owner(
        unique_email("t7_leave_owner"), "Leave Org"
    )
    _, _, other_org_id, _ = register_org_owner(unique_email("t7_leave_other_owner"), "Untouched Org")

    # Add admin, recruiter, viewer; also add recruiter to other_org_id to verify cross-org isolation
    admin_id, _, _, admin_headers = add_member(org_id, unique_email("t7_leave_admin"), "admin")
    recruiter_id, _, recruiter_token, recruiter_headers = add_member(
        org_id, unique_email("t7_leave_recruiter"), "recruiter"
    )
    viewer_id, _, _, viewer_headers = add_member(org_id, unique_email("t7_leave_viewer"), "viewer")
    db = SessionLocal()
    try:
        db.add(OrganizationMembership(organization_id=other_org_id, user_id=recruiter_id, role="viewer"))
        db.commit()
    finally:
        db.close()

    # Unauthenticated and non-member cannot leave
    assert client.delete(f"/organizations/{org_id}/leave").status_code == 401
    _, non_member_token = register_account(unique_email("t7_leave_nonmember"))
    assert (
        client.delete(
            f"/organizations/{org_id}/leave",
            headers={"Authorization": f"Bearer {non_member_token}", "X-Organization-ID": str(org_id)},
        ).status_code
        == 403
    )

    # Owner cannot leave without transferring ownership -> 409 Conflict
    assert client.delete(f"/organizations/{org_id}/leave", headers=owner_headers).status_code == 409

    # Owner cannot remove themselves via member-removal endpoint -> 409 Conflict
    members = client.get(f"/organizations/{org_id}/members", headers=owner_headers).json()
    owner_membership_id = next(m["id"] for m in members if m["user_id"] == owner_id)
    assert (
        client.delete(
            f"/organizations/{org_id}/members/{owner_membership_id}",
            headers=owner_headers,
        ).status_code
        == 409
    )
    # Admin also cannot remove owner -> 409 Conflict
    assert (
        client.delete(
            f"/organizations/{org_id}/members/{owner_membership_id}",
            headers=admin_headers,
        ).status_code
        == 409
    )

    # Admin, recruiter, and viewer can each leave cleanly
    for leaving_headers in (admin_headers, recruiter_headers, viewer_headers):
        res = client.delete(f"/organizations/{org_id}/leave", headers=leaving_headers)
        assert res.status_code == 200, res.text
        assert res.json() == {"organization_id": org_id, "left": True}
        assert client.get(f"/organizations/{org_id}/members", headers=leaving_headers).status_code == 403

    # Recruiter's membership in other_org_id was completely unaffected
    recruiter_me = client.get("/auth/me", headers={"Authorization": f"Bearer {recruiter_token}"}).json()
    assert recruiter_me["organizations"] == [
        {"id": other_org_id, "name": "Untouched Org", "role": "viewer", "status": "active"}
    ]

    # Owner remains the sole member/owner of org_id
    assert owner_ids_in_org(org_id) == [owner_id]
    remaining = client.get(f"/organizations/{org_id}/members", headers=owner_headers).json()
    assert [m["user_id"] for m in remaining] == [owner_id]


# ---------------------------------------------------------------------------
# C. Database single-owner constraint and migration round-trip
# ---------------------------------------------------------------------------


def test_database_single_owner_index_blocks_duplicate_owners_and_migrates_cleanly(monkeypatch):
    from sqlalchemy import text
    from tests.org_helpers import isolated_migration_schema

    owner_id, _, org_id, _ = register_org_owner(unique_email("t7_db_owner"), "Single Owner DB Org")
    second_user_id, _ = register_account(unique_email("t7_db_second"))

    # Direct DB insertion of a second owner in the same org is blocked by uq_org_single_owner
    db = SessionLocal()
    try:
        db.add(OrganizationMembership(organization_id=org_id, user_id=second_user_id, role="owner"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    finally:
        db.close()

    # Migration downgrade -> re-upgrade round-trip in an isolated disposable schema
    with isolated_migration_schema(monkeypatch, "t7_mig") as (schema_name, alembic_cfg, isolated_engine):
        command.upgrade(alembic_cfg, "a4d9e2f83b25")
        isolated_engine.dispose()

        with isolated_engine.begin() as conn:
            iso_owner_id = conn.execute(
                text(
                    "INSERT INTO users (email, hashed_password, full_name) "
                    "VALUES (:email, :pw, 'Owner') RETURNING id"
                ),
                {"email": unique_email("t7_iso_owner"), "pw": hash_password(PASSWORD)},
            ).scalar_one()
            iso_org_id = conn.execute(
                text("INSERT INTO organizations (name, created_by) VALUES ('Iso Single Owner Org', :uid) RETURNING id"),
                {"uid": iso_owner_id},
            ).scalar_one()
            conn.execute(
                text(
                    "INSERT INTO organization_memberships (organization_id, user_id, role) "
                    "VALUES (:oid, :uid, 'owner')"
                ),
                {"oid": iso_org_id, "uid": iso_owner_id},
            )

        command.downgrade(alembic_cfg, "f3c8d1e92a14")
        isolated_engine.dispose()
        indexes_down = {
            idx["name"]
            for idx in inspect(isolated_engine).get_indexes("organization_memberships", schema=schema_name)
        }
        assert "uq_org_single_owner" not in indexes_down

        command.upgrade(alembic_cfg, "head")
        isolated_engine.dispose()

        indexes_up = {
            idx["name"]
            for idx in inspect(isolated_engine).get_indexes("organization_memberships", schema=schema_name)
        }
        assert "uq_org_single_owner" in indexes_up

        with isolated_engine.connect() as conn:
            iso_owners = conn.execute(
                text(
                    "SELECT user_id FROM organization_memberships "
                    "WHERE organization_id = :oid AND role = 'owner'"
                ),
                {"oid": iso_org_id},
            ).scalars().all()
            assert iso_owners == [iso_owner_id]

    assert owner_ids_in_org(org_id) == [owner_id]


# ---------------------------------------------------------------------------
# D. PostgreSQL-backed concurrency tests
# ---------------------------------------------------------------------------


def test_concurrent_ownership_transfers_produce_exactly_one_owner():
    owner_id, _, org_id, owner_headers = register_org_owner(
        unique_email("t7_conc_tr_owner"), "Concurrent Transfer Org"
    )
    target_a_id, _, _, _ = add_member(org_id, unique_email("t7_conc_tr_a"), "admin")
    target_b_id, _, _, _ = add_member(org_id, unique_email("t7_conc_tr_b"), "recruiter")
    barrier = Barrier(2)

    def run_transfer(target_id: int) -> int:
        with TestClient(app) as local_client:
            barrier.wait(timeout=10)
            resp = local_client.post(
                f"/organizations/{org_id}/transfer-ownership",
                json={"new_owner_user_id": target_id},
                headers=owner_headers,
            )
            return resp.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(run_transfer, (target_a_id, target_b_id)))

    assert statuses == [200, 403]
    owners = owner_ids_in_org(org_id)
    assert len(owners) == 1
    assert owners[0] in {target_a_id, target_b_id}
    assert owner_id not in owners


def test_concurrent_transfer_and_target_leave_preserves_single_owner():
    owner_id, _, org_id, owner_headers = register_org_owner(
        unique_email("t7_conc_tl_owner"), "Transfer vs Leave Org"
    )
    target_id, _, _, target_headers = add_member(org_id, unique_email("t7_conc_tl_target"), "admin")
    barrier = Barrier(2)

    def do_transfer() -> int:
        with TestClient(app) as local_client:
            barrier.wait(timeout=10)
            return local_client.post(
                f"/organizations/{org_id}/transfer-ownership",
                json={"new_owner_user_id": target_id},
                headers=owner_headers,
            ).status_code

    def do_leave() -> int:
        with TestClient(app) as local_client:
            barrier.wait(timeout=10)
            return local_client.delete(
                f"/organizations/{org_id}/leave",
                headers=target_headers,
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_transfer = pool.submit(do_transfer)
        f_leave = pool.submit(do_leave)
        transfer_status = f_transfer.result()
        leave_status = f_leave.result()

    owners = owner_ids_in_org(org_id)
    assert len(owners) == 1
    if transfer_status == 200:
        assert leave_status == 409
        assert owners == [target_id]
    else:
        assert transfer_status == 404
        assert leave_status == 200
        assert owners == [owner_id]


def test_concurrent_transfer_and_member_removal_preserves_single_owner():
    owner_id, _, org_id, owner_headers = register_org_owner(
        unique_email("t7_conc_trm_owner"), "Transfer vs Remove Org"
    )
    _, _, _, admin_headers = add_member(org_id, unique_email("t7_conc_trm_admin"), "admin")
    target_id, target_membership_id, _, _ = add_member(
        org_id, unique_email("t7_conc_trm_recruiter"), "recruiter"
    )
    barrier = Barrier(2)

    def do_transfer() -> int:
        with TestClient(app) as local_client:
            barrier.wait(timeout=10)
            return local_client.post(
                f"/organizations/{org_id}/transfer-ownership",
                json={"new_owner_user_id": target_id},
                headers=owner_headers,
            ).status_code

    def do_remove() -> int:
        with TestClient(app) as local_client:
            barrier.wait(timeout=10)
            return local_client.delete(
                f"/organizations/{org_id}/members/{target_membership_id}",
                headers=admin_headers,
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_transfer = pool.submit(do_transfer)
        f_remove = pool.submit(do_remove)
        transfer_status = f_transfer.result()
        remove_status = f_remove.result()

    owners = owner_ids_in_org(org_id)
    assert len(owners) == 1
    if transfer_status == 200:
        assert remove_status == 409
        assert owners == [target_id]
    else:
        assert transfer_status == 404
        assert remove_status == 200
        assert owners == [owner_id]


def test_concurrent_leave_requests_are_safe_and_consistent():
    owner_id, _, org_id, _ = register_org_owner(unique_email("t7_conc_lv_owner"), "Concurrent Leave Org")
    member_id, _, _, member_headers = add_member(org_id, unique_email("t7_conc_lv_member"), "viewer")
    barrier = Barrier(2)

    def do_leave(_: int) -> int:
        with TestClient(app) as local_client:
            barrier.wait(timeout=10)
            return local_client.delete(
                f"/organizations/{org_id}/leave",
                headers=member_headers,
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(do_leave, (0, 1)))

    assert statuses[0] == 200
    assert statuses[1] in {403, 404}
    assert owner_ids_in_org(org_id) == [owner_id]
    db = SessionLocal()
    try:
        remaining = (
            db.query(OrganizationMembership)
            .filter(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == member_id,
            )
            .count()
        )
        assert remaining == 0
    finally:
        db.close()


def test_transfer_ownership_enforces_target_ownership_limit_and_frees_previous_owner_slot():
    owner_id, _, org_a_id, owner_a_headers = register_org_owner(
        unique_email("t7_quota_owner_a"), "Org A"
    )
    # Member already owns Org B (regular user at 1-org cap)
    member_id, _, org_b_id, member_b_headers = register_org_owner(
        unique_email("t7_quota_member_b"), "Org B"
    )
    # Add member_id as admin of Org A via invitation
    invite = client.post(
        f"/organizations/{org_a_id}/invitations",
        json={"email": client.get("/auth/me", headers=member_b_headers).json()["email"], "role": "admin"},
        headers=owner_a_headers,
    )
    assert invite.status_code == 201, invite.text
    assert (
        client.post(
            "/organizations/invitations/accept",
            json={"token": invite.json()["token"]},
            headers={"Authorization": member_b_headers["Authorization"]},
        ).status_code
        == 200
    )

    # Cannot transfer Org A ownership to regular user who already owns Org B -> 403
    blocked = client.post(
        f"/organizations/{org_a_id}/transfer-ownership",
        json={"new_owner_user_id": member_id},
        headers=owner_a_headers,
    )
    assert blocked.status_code == 403
    assert "limit" in blocked.json()["detail"].lower()
    assert owner_ids_in_org(org_a_id) == [owner_id]

    # Add a 0-owned-org user to Org A and transfer ownership to them -> 200
    zero_id, _, _, zero_headers = add_member(org_a_id, unique_email("t7_quota_zero"), "admin")
    transferred = client.post(
        f"/organizations/{org_a_id}/transfer-ownership",
        json={"new_owner_user_id": zero_id},
        headers=owner_a_headers,
    )
    assert transferred.status_code == 200, transferred.text
    assert owner_ids_in_org(org_a_id) == [zero_id]

    # Former owner now owns 0 orgs and can create a new one; new owner is blocked at 1
    assert (
        client.post(
            "/organizations/",
            json={"name": "Post Transfer New Org"},
            headers={"Authorization": owner_a_headers["Authorization"]},
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/organizations/",
            json={"name": "Blocked New Owner Second Org"},
            headers={"Authorization": zero_headers["Authorization"]},
        ).status_code
        == 403
    )
    assert org_b_id > 0
