from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from alembic import command
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from app.core.security import hash_password
from app.database import SessionLocal, engine
from app.models.models import (
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    User,
)
from main import app
from tests.org_helpers import (
    DEFAULT_TEST_PASSWORD,
    add_member,
    create_platform_admin,
    owner_ids_in_org,
    register_account,
    register_org_owner,
    unique_email,
)


client = TestClient(app)
PASSWORD = DEFAULT_TEST_PASSWORD


# ---------------------------------------------------------------------------
# A. Organization status, suspend, reactivate, inspect & authorization
# ---------------------------------------------------------------------------


def test_organization_status_lifecycle_and_platform_admin_authorization():
    pa_id, _, pa_headers = create_platform_admin()
    _, _, inactive_pa_headers = create_platform_admin(is_active=False)
    owner_id, _, org_id, owner_headers = register_org_owner(unique_email("t9_owner"), "Lifecycle Org")
    _, _, _, admin_headers = add_member(org_id, unique_email("t9_admin"), "admin", legacy_role="admin")
    _, _, _, recruiter_headers = add_member(org_id, unique_email("t9_rec"), "recruiter")
    _, _, _, viewer_headers = add_member(org_id, unique_email("t9_view"), "viewer")
    _, nonmember_token = register_account(unique_email("t9_nonmember"))

    # New organization defaults to active with no suspension metadata
    status_res = client.get(f"/organizations/{org_id}/status", headers=pa_headers)
    assert status_res.status_code == 200, status_res.text
    status_body = status_res.json()
    assert status_body["id"] == org_id
    assert status_body["name"] == "Lifecycle Org"
    assert status_body["status"] == "active"
    assert status_body["suspended_at"] is None
    assert status_body["suspended_by"] is None
    assert status_body["reactivated_at"] is None
    assert status_body["reactivated_by"] is None
    assert status_body["current_owner_user_id"] == owner_id
    assert status_body["current_owner_is_active"] is True

    # Unknown organization -> 404
    assert client.get("/organizations/999999999/status", headers=pa_headers).status_code == 404
    assert client.post("/organizations/999999999/suspend", headers=pa_headers).status_code == 404
    assert client.post("/organizations/999999999/reactivate", headers=pa_headers).status_code == 404

    # Authorization denials on /status, /suspend, /reactivate
    for method, path in (
        ("get", f"/organizations/{org_id}/status"),
        ("post", f"/organizations/{org_id}/suspend"),
        ("post", f"/organizations/{org_id}/reactivate"),
    ):
        assert getattr(client, method)(path).status_code == 401
        assert getattr(client, method)(path, headers=inactive_pa_headers).status_code == 401
        for hdrs in (
            owner_headers,
            admin_headers,
            recruiter_headers,
            viewer_headers,
            {"Authorization": f"Bearer {nonmember_token}"},
        ):
            assert getattr(client, method)(path, headers=hdrs).status_code == 403

    # Reactivating an already active org returns 409 Conflict
    assert client.post(f"/organizations/{org_id}/reactivate", headers=pa_headers).status_code == 409

    # Platform Admin suspends active org
    suspended = client.post(f"/organizations/{org_id}/suspend", headers=pa_headers)
    assert suspended.status_code == 200, suspended.text
    sus_body = suspended.json()
    assert sus_body["status"] == "suspended"
    assert sus_body["suspended_at"] is not None
    assert sus_body["suspended_by"] == pa_id

    # Suspending an already suspended org returns 409 Conflict
    assert client.post(f"/organizations/{org_id}/suspend", headers=pa_headers).status_code == 409

    # Platform Admin reactivates suspended org
    reactivated = client.post(f"/organizations/{org_id}/reactivate", headers=pa_headers)
    assert reactivated.status_code == 200, reactivated.text
    re_body = reactivated.json()
    assert re_body["status"] == "active"
    assert re_body["suspended_at"] is None
    assert re_body["suspended_by"] is None
    assert re_body["reactivated_at"] is not None
    assert re_body["reactivated_by"] == pa_id

    # Platform Admin was never implicitly added as a member
    db = SessionLocal()
    try:
        assert (
            db.query(OrganizationMembership)
            .filter(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == pa_id,
            )
            .count()
            == 0
        )
    finally:
        db.close()


def test_organization_status_db_constraints_reject_invalid_values():
    _, _, org_id, _ = register_org_owner(unique_email("t9_ck_owner"), "Constraint Org")
    db = SessionLocal()
    try:
        org = db.get(Organization, org_id)
        org.status = "deleted"
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # Suspended without suspended_at / suspended_by violates consistency constraint
        org = db.get(Organization, org_id)
        org.status = "suspended"
        org.suspended_at = None
        org.suspended_by = None
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    finally:
        db.close()


# ---------------------------------------------------------------------------
# B. Central suspension enforcement (header, path, global unaffected)
# ---------------------------------------------------------------------------


def test_suspension_blocks_header_and_path_org_routes_while_preserving_global_auth():
    _, _, pa_headers = create_platform_admin()
    owner_email = unique_email("t9_enf_owner")
    owner_id, owner_token, org_id, owner_headers = register_org_owner(owner_email, "Suspended Co")
    recruiter_id, rec_membership_id, _, recruiter_headers = add_member(
        org_id, unique_email("t9_enf_rec"), "recruiter"
    )
    inactive_member_id, _, _, _ = add_member(
        org_id, unique_email("t9_enf_inactive"), "viewer", is_active=False
    )
    _, nonmember_token = register_account(unique_email("t9_enf_nonmember"))

    # Create a job while org is active
    job_res = client.post(
        "/jobs/",
        json={
            "title": "Preserved Job",
            "description": "Must survive suspension and reactivation.",
            "required_skills": ["python"],
            "min_years_experience": 1,
            "min_education_level": "bachelor",
        },
        headers=owner_headers,
    )
    assert job_res.status_code == 200, job_res.text
    job_id = job_res.json()["id"]

    # Suspend organization
    assert client.post(f"/organizations/{org_id}/suspend", headers=pa_headers).status_code == 200

    # 1. Header-based scoped endpoints reject active members with 409 Conflict
    assert client.get("/jobs/", headers=owner_headers).status_code == 409
    assert (
        client.post(
            "/jobs/",
            json={"title": "Blocked", "description": "Org suspended"},
            headers=owner_headers,
        ).status_code
        == 409
    )
    assert client.get(f"/jobs/{job_id}", headers=owner_headers).status_code == 409
    assert client.get(f"/jobs/{job_id}/resumes/", headers=owner_headers).status_code == 409
    assert client.get(f"/jobs/{job_id}/resumes/batches", headers=owner_headers).status_code == 409
    assert client.get(f"/jobs/{job_id}/scoring-runs/latest", headers=owner_headers).status_code == 409

    # 2. Path-based scoped endpoints reject active members with 409 Conflict
    assert client.get(f"/organizations/{org_id}/members", headers=owner_headers).status_code == 409
    assert client.get(f"/organizations/{org_id}/invitations", headers=owner_headers).status_code == 409
    assert client.delete(f"/organizations/{org_id}/leave", headers=recruiter_headers).status_code == 409
    assert (
        client.post(
            f"/organizations/{org_id}/transfer-ownership",
            json={"new_owner_user_id": recruiter_id},
            headers=owner_headers,
        ).status_code
        == 409
    )
    assert (
        client.patch(
            f"/organizations/{org_id}/members/{rec_membership_id}",
            params={"role": "viewer"},
            headers=owner_headers,
        ).status_code
        == 409
    )
    assert (
        client.delete(
            f"/organizations/{org_id}/members/{rec_membership_id}",
            headers=owner_headers,
        ).status_code
        == 409
    )

    # 3. Non-members (and Platform Admin without membership) still receive 403 (no status disclosure)
    assert (
        client.get(
            "/jobs/",
            headers={"Authorization": f"Bearer {nonmember_token}", "X-Organization-ID": str(org_id)},
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/jobs/",
            headers={**pa_headers, "X-Organization-ID": str(org_id)},
        ).status_code
        == 403
    )

    # 4. Global account endpoints continue working for active members of a suspended org
    auth_client = TestClient(app, base_url="https://testserver")
    login = auth_client.post("/auth/login", json={"email": owner_email, "password": PASSWORD})
    assert login.status_code == 200
    fresh_token = login.json()["access_token"]
    assert auth_client.get("/auth/me", headers={"Authorization": f"Bearer {fresh_token}"}).status_code == 200
    assert auth_client.get("/organizations/", headers={"Authorization": f"Bearer {fresh_token}"}).status_code == 200
    assert auth_client.post("/auth/refresh").status_code == 200
    assert auth_client.post("/auth/logout").status_code == 200

    # 5. Reactivate restores normal access, preserves job/roles, and does NOT activate inactive users
    assert client.post(f"/organizations/{org_id}/reactivate", headers=pa_headers).status_code == 200
    assert client.get(f"/jobs/{job_id}", headers=owner_headers).status_code == 200
    assert client.get(f"/organizations/{org_id}/members", headers=owner_headers).status_code == 200
    db = SessionLocal()
    try:
        assert db.get(User, inactive_member_id).is_active is False
    finally:
        db.close()


# ---------------------------------------------------------------------------
# C. Invitation behavior during suspension & after reactivation
# ---------------------------------------------------------------------------


def test_invitations_during_suspension_preview_accept_admin_revoke_and_reactivation():
    _, _, pa_headers = create_platform_admin()
    _, _, org_id, owner_headers = register_org_owner(unique_email("t9_inv_owner"), "Suspended Invite Org")

    # Create two pending invitations before suspension
    invitee_keep_email = unique_email("t9_inv_keep")
    invitee_revoke_email = unique_email("t9_inv_revoke")
    inv_keep = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": invitee_keep_email, "role": "recruiter"},
        headers=owner_headers,
    )
    inv_revoke = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": invitee_revoke_email, "role": "viewer"},
        headers=owner_headers,
    )
    assert inv_keep.status_code == 201 and inv_revoke.status_code == 201
    keep_token = inv_keep.json()["token"]
    keep_id = inv_keep.json()["id"]
    revoke_id = inv_revoke.json()["id"]
    revoke_token = inv_revoke.json()["token"]

    _, invitee_jwt = register_account(invitee_keep_email)
    invitee_headers = {"Authorization": f"Bearer {invitee_jwt}"}

    # Suspend organization
    assert client.post(f"/organizations/{org_id}/suspend", headers=pa_headers).status_code == 200

    # 1. Cannot create new invitations while suspended -> 409
    assert (
        client.post(
            f"/organizations/{org_id}/invitations",
            json={"email": unique_email("t9_inv_new"), "role": "viewer"},
            headers=owner_headers,
        ).status_code
        == 409
    )

    # 2. Preview indicates organization is suspended without leaking tokens/hashes
    preview = client.post(
        "/organizations/invitations/preview",
        json={"token": keep_token},
        headers=invitee_headers,
    )
    assert preview.status_code == 200, preview.text
    p_body = preview.json()
    assert p_body["organization_name"] == "Suspended Invite Org"
    assert p_body["email"] == invitee_keep_email
    assert p_body["role"] == "recruiter"
    assert p_body["organization_status"] == "suspended"
    assert p_body["valid"] is False
    assert keep_token not in preview.text
    assert "token_hash" not in preview.text

    # 3. Cannot accept pending invitation while suspended -> 409; invitation remains pending
    assert (
        client.post(
            "/organizations/invitations/accept",
            json={"token": keep_token},
            headers=invitee_headers,
        ).status_code
        == 409
    )
    db = SessionLocal()
    try:
        keep_row = db.get(OrganizationInvitation, keep_id)
        assert keep_row is not None and keep_row.status == "pending" and keep_row.accepted_at is None
    finally:
        db.close()

    # 4. Platform Admin can revoke pending invitation during suspension; non-PA gets 403
    assert (
        client.delete(
            f"/organizations/{org_id}/admin/invitations/{revoke_id}",
            headers=owner_headers,
        ).status_code
        == 403
    )
    admin_rev = client.delete(
        f"/organizations/{org_id}/admin/invitations/{revoke_id}",
        headers=pa_headers,
    )
    assert admin_rev.status_code == 200, admin_rev.text
    assert admin_rev.json()["status"] == "revoked"
    assert revoke_token not in admin_rev.text
    assert (
        client.delete(
            f"/organizations/{org_id}/admin/invitations/{revoke_id}",
            headers=pa_headers,
        ).status_code
        == 409
    )

    # 5. Reactivating does NOT silently accept pending invitations; user can now preview & accept
    assert client.post(f"/organizations/{org_id}/reactivate", headers=pa_headers).status_code == 200
    assert client.get("/auth/me", headers=invitee_headers).json()["organizations"] == []

    preview_active = client.post(
        "/organizations/invitations/preview",
        json={"token": keep_token},
        headers=invitee_headers,
    )
    assert preview_active.status_code == 200
    assert preview_active.json()["valid"] is True
    assert preview_active.json()["organization_status"] == "active"

    accepted = client.post(
        "/organizations/invitations/accept",
        json={"token": keep_token},
        headers=invitee_headers,
    )
    assert accepted.status_code == 200
    assert accepted.json() == {"organization_id": org_id, "role": "recruiter"}

    # Replay remains rejected
    assert (
        client.post(
            "/organizations/invitations/accept",
            json={"token": keep_token},
            headers=invitee_headers,
        ).status_code
        == 400
    )


# ---------------------------------------------------------------------------
# D. Owner recovery (happy path, validations, audit, active/suspended orgs)
# ---------------------------------------------------------------------------


def test_platform_admin_recovers_ownership_when_owner_inactive_and_records_audit():
    from app.models.models import OrganizationOwnershipRecovery

    pa_id, _, pa_headers = create_platform_admin()
    owner_id, _, org_id, owner_headers = register_org_owner(unique_email("t9_rec_owner"), "Recovery Org")
    admin_id, _, _, admin_headers = add_member(org_id, unique_email("t9_rec_admin"), "admin")
    inactive_target_id, _, _, _ = add_member(
        org_id, unique_email("t9_rec_inactive_target"), "recruiter", is_active=False
    )
    non_member_id, _ = register_account(unique_email("t9_rec_nonmember"))

    url = f"/organizations/{org_id}/recover-ownership"

    # Non-Platform-Admin cannot invoke recovery -> 403
    assert client.post(url, json={"new_owner_user_id": admin_id}, headers=owner_headers).status_code == 403
    assert client.post(url, json={"new_owner_user_id": admin_id}, headers=admin_headers).status_code == 403
    assert client.post(url, json={"new_owner_user_id": admin_id}).status_code == 401

    # Cannot recover while current owner is still ACTIVE -> 409
    assert client.post(url, json={"new_owner_user_id": admin_id}, headers=pa_headers).status_code == 409

    # Deactivate current owner & suspend org (recovery must work even while suspended)
    db = SessionLocal()
    try:
        db.get(User, owner_id).is_active = False
        db.commit()
    finally:
        db.close()
    assert client.post(f"/organizations/{org_id}/suspend", headers=pa_headers).status_code == 200

    # Validation rejections
    assert client.post(url, json={"new_owner_user_id": owner_id}, headers=pa_headers).status_code == 400
    assert client.post(url, json={"new_owner_user_id": inactive_target_id}, headers=pa_headers).status_code == 400
    assert client.post(url, json={"new_owner_user_id": non_member_id}, headers=pa_headers).status_code == 404
    assert client.post(url, json={"new_owner_user_id": 999_999_999}, headers=pa_headers).status_code == 404
    assert (
        client.post(
            url,
            json={"new_owner_user_id": admin_id, "recovered_by": 1},
            headers=pa_headers,
        ).status_code
        == 422
    )

    # Successful recovery to eligible active member
    recovered = client.post(
        url,
        json={"new_owner_user_id": admin_id, "reason": "Original owner account deactivated"},
        headers=pa_headers,
    )
    assert recovered.status_code == 200, recovered.text
    r_body = recovered.json()
    assert r_body["organization_id"] == org_id
    assert r_body["previous_owner_user_id"] == owner_id
    assert r_body["previous_owner_role"] == "admin"
    assert r_body["new_owner_user_id"] == admin_id
    assert r_body["new_owner_role"] == "owner"
    assert r_body["recovered_by"] == pa_id
    assert r_body["reason"] == "Original owner account deactivated"
    assert r_body["recovered_at"] is not None

    # Verify DB invariants: single owner, inactive owner preserved as admin & still inactive, audit persisted
    assert owner_ids_in_org(org_id) == [admin_id]
    db = SessionLocal()
    try:
        prev_user = db.get(User, owner_id)
        assert prev_user.is_active is False
        prev_membership = (
            db.query(OrganizationMembership)
            .filter(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == owner_id,
            )
            .one()
        )
        assert prev_membership.role == "admin"

        audits = (
            db.query(OrganizationOwnershipRecovery)
            .filter(OrganizationOwnershipRecovery.organization_id == org_id)
            .all()
        )
        assert len(audits) == 1
        assert audits[0].previous_owner_user_id == owner_id
        assert audits[0].new_owner_user_id == admin_id
        assert audits[0].recovered_by == pa_id
        assert audits[0].reason == "Original owner account deactivated"
    finally:
        db.close()

    # Non-member was never implicitly added
    db = SessionLocal()
    try:
        assert (
            db.query(OrganizationMembership)
            .filter(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == non_member_id,
            )
            .count()
            == 0
        )
    finally:
        db.close()

    # Audit FK uses ON DELETE CASCADE so deleted organizations remove recovery audit rows
    fks = inspect(engine).get_foreign_keys("organization_ownership_recoveries")
    org_fk = next(fk for fk in fks if fk["constrained_columns"] == ["organization_id"])
    assert org_fk["referred_table"] == "organizations"
    assert org_fk.get("options", {}).get("ondelete") == "CASCADE"


# ---------------------------------------------------------------------------
# E. PostgreSQL-backed concurrency tests
# ---------------------------------------------------------------------------


def test_concurrent_suspend_and_reactivate_are_serialized_safely():
    _, _, pa_headers = create_platform_admin()
    _, _, org_id, _ = register_org_owner(unique_email("t9_conc_sus_owner"), "Conc Suspend Org")

    barrier_s = Barrier(2)

    def do_suspend(_: int) -> int:
        with TestClient(app) as local_client:
            barrier_s.wait(timeout=10)
            return local_client.post(f"/organizations/{org_id}/suspend", headers=pa_headers).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        sus_statuses = sorted(pool.map(do_suspend, (0, 1)))
    assert sus_statuses == [200, 409]

    barrier_r = Barrier(2)

    def do_reactivate(_: int) -> int:
        with TestClient(app) as local_client:
            barrier_r.wait(timeout=10)
            return local_client.post(f"/organizations/{org_id}/reactivate", headers=pa_headers).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        re_statuses = sorted(pool.map(do_reactivate, (0, 1)))
    assert re_statuses == [200, 409]


def test_concurrent_owner_recoveries_produce_single_owner_and_single_audit():
    from app.models.models import OrganizationOwnershipRecovery

    _, _, pa_headers = create_platform_admin()
    owner_id, _, org_id, _ = register_org_owner(unique_email("t9_conc_rec_owner"), "Conc Recovery Org")
    target_a_id, _, _, _ = add_member(org_id, unique_email("t9_conc_rec_a"), "admin")
    target_b_id, _, _, _ = add_member(org_id, unique_email("t9_conc_rec_b"), "recruiter")

    db = SessionLocal()
    try:
        db.get(User, owner_id).is_active = False
        db.commit()
    finally:
        db.close()

    barrier = Barrier(2)

    def do_recover(target_id: int) -> int:
        with TestClient(app) as local_client:
            barrier.wait(timeout=10)
            return local_client.post(
                f"/organizations/{org_id}/recover-ownership",
                json={"new_owner_user_id": target_id},
                headers=pa_headers,
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(do_recover, (target_a_id, target_b_id)))

    assert statuses == [200, 409]
    owners = owner_ids_in_org(org_id)
    assert len(owners) == 1
    assert owners[0] in {target_a_id, target_b_id}
    db = SessionLocal()
    try:
        assert (
            db.query(OrganizationOwnershipRecovery)
            .filter(OrganizationOwnershipRecovery.organization_id == org_id)
            .count()
            == 1
        )
    finally:
        db.close()


def test_concurrent_owner_recovery_and_target_leave_preserves_single_owner():
    _, _, pa_headers = create_platform_admin()
    owner_id, _, org_id, _ = register_org_owner(unique_email("t9_conc_rl_owner"), "Recover vs Leave Org")
    target_id, _, _, target_headers = add_member(org_id, unique_email("t9_conc_rl_target"), "admin")

    db = SessionLocal()
    try:
        db.get(User, owner_id).is_active = False
        db.commit()
    finally:
        db.close()

    barrier = Barrier(2)

    def do_recover() -> tuple[int, str]:
        with TestClient(app) as local_client:
            barrier.wait(timeout=10)
            resp = local_client.post(
                f"/organizations/{org_id}/recover-ownership",
                json={"new_owner_user_id": target_id},
                headers=pa_headers,
            )
            return resp.status_code, resp.json().get("detail", "")

    def do_leave() -> int:
        with TestClient(app) as local_client:
            barrier.wait(timeout=10)
            return local_client.delete(
                f"/organizations/{org_id}/leave",
                headers=target_headers,
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_rec = pool.submit(do_recover)
        f_lv = pool.submit(do_leave)
        rec_status, rec_detail = f_rec.result()
        lv_status = f_lv.result()

    owners = owner_ids_in_org(org_id)
    assert len(owners) == 1
    if rec_status == 200:
        assert lv_status == 409
        assert owners == [target_id]
    else:
        assert rec_status == 404
        assert rec_detail == "Target user is not a member of this organization"
        assert lv_status == 200
        assert owners == [owner_id]


# ---------------------------------------------------------------------------
# F. Migration round-trip test
# ---------------------------------------------------------------------------


def test_org_t9_migration_downgrade_and_reupgrade_preserves_organizations(monkeypatch):
    from sqlalchemy import text
    from tests.org_helpers import isolated_migration_schema

    with isolated_migration_schema(monkeypatch, "t9_mig") as (schema_name, alembic_cfg, isolated_engine):
        command.upgrade(alembic_cfg, "b6e2f9c41d30")
        isolated_engine.dispose()

        with isolated_engine.begin() as conn:
            uid = conn.execute(
                text(
                    "INSERT INTO users (email, hashed_password, full_name) "
                    "VALUES (:email, :pw, 'Owner') RETURNING id"
                ),
                {"email": unique_email("t9_mig_owner"), "pw": hash_password(PASSWORD)},
            ).scalar_one()
            org_id = conn.execute(
                text(
                    "INSERT INTO organizations (name, created_by, status) "
                    "VALUES ('Mig Preserve Org', :uid, 'active') RETURNING id"
                ),
                {"uid": uid},
            ).scalar_one()

        command.downgrade(alembic_cfg, "a4d9e2f83b25")
        isolated_engine.dispose()

        insp_down = inspect(isolated_engine)
        org_cols_down = {c["name"] for c in insp_down.get_columns("organizations", schema=schema_name)}
        assert "status" not in org_cols_down
        assert "suspended_at" not in org_cols_down
        assert "organization_ownership_recoveries" not in insp_down.get_table_names(schema=schema_name)

        command.upgrade(alembic_cfg, "head")
        isolated_engine.dispose()

        insp_up = inspect(isolated_engine)
        org_cols_up = {c["name"] for c in insp_up.get_columns("organizations", schema=schema_name)}
        assert {"status", "suspended_at", "suspended_by", "reactivated_at", "reactivated_by"} <= org_cols_up
        assert "organization_ownership_recoveries" in insp_up.get_table_names(schema=schema_name)

        with isolated_engine.connect() as conn:
            status_val = conn.execute(
                text("SELECT status FROM organizations WHERE id = :oid"),
                {"oid": org_id},
            ).scalar_one()
            assert status_val == "active"


def test_recover_ownership_enforces_target_ownership_limit():
    _, _, pa_headers = create_platform_admin()
    owner_id, _, org_a_id, owner_headers = register_org_owner(
        unique_email("t9_rec_limit_owner"), "Recovery Limit Org A"
    )
    existing_owner_id, _, _org_b_id, existing_owner_headers = register_org_owner(
        unique_email("t9_rec_limit_target"), "Recovery Limit Org B"
    )
    existing_owner_email = client.get("/auth/me", headers=existing_owner_headers).json()["email"]
    inv = client.post(
        f"/organizations/{org_a_id}/invitations",
        json={"email": existing_owner_email, "role": "admin"},
        headers=owner_headers,
    )
    assert inv.status_code == 201, inv.text
    assert (
        client.post(
            "/organizations/invitations/accept",
            json={"token": inv.json()["token"]},
            headers={"Authorization": existing_owner_headers["Authorization"]},
        ).status_code
        == 200
    )

    db = SessionLocal()
    try:
        db.get(User, owner_id).is_active = False
        db.commit()
    finally:
        db.close()

    resp = client.post(
        f"/organizations/{org_a_id}/recover-ownership",
        json={"new_owner_user_id": existing_owner_id, "reason": "Owner inactive"},
        headers=pa_headers,
    )
    assert resp.status_code == 403
    assert "limit" in resp.json()["detail"].lower()
