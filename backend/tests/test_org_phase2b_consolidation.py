"""Phase 2B consolidation regression tests for AUD-07 and AUD-09.

Covers:
- AUD-07A: Platform Admin promotion CLI closes initial transaction before input()
  and re-locks/re-validates User.is_active after confirmation.
- AUD-07B: Organization creation locks target initial owner User row and rejects
  concurrently deactivated accounts.
- AUD-07C: Organization request approval locks requester User row and rejects
  concurrently deactivated requesters without creating an organization.
- AUD-07D: Membership mutations reload caller User after db.expire_all() and
  reject callers deactivated after the FastAPI dependency check.
- AUD-09: Self-action checks in update_member_role and remove_member execute
  before admin-vs-admin checks, returning clear 400 responses for admins while
  preserving owner protection (400/409) and role hierarchy (403).
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import event, func

from app.core.security import create_access_token, hash_password
from app.database import SessionLocal, engine
from app.models.models import (
    Organization,
    OrganizationMembership,
    OrganizationRequest,
    User,
)
from app.promote_platform_admin import promote_platform_admin
from main import app
from tests.org_helpers import (
    DEFAULT_TEST_PASSWORD,
    provision_owner_organization,
    register_account,
    unique_email,
)


client = TestClient(app)
PASSWORD = DEFAULT_TEST_PASSWORD


def create_platform_admin() -> tuple[int, str, dict[str, str]]:
    email = unique_email("p2b_pa")
    db = SessionLocal()
    try:
        user = User(
            email=email,
            hashed_password=hash_password(PASSWORD),
            full_name="Phase 2B Platform Admin",
            is_active=True,
            is_platform_admin=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        uid = user.id
    finally:
        db.close()
    token = create_access_token({"sub": email})
    return uid, email, {"Authorization": f"Bearer {token}"}


def register_org_owner(prefix: str) -> tuple[int, int, dict[str, str]]:
    email = unique_email(prefix)
    user_id, token = register_account(email)
    org_id = provision_owner_organization(email, name=f"Org {prefix}")
    return user_id, org_id, {"Authorization": f"Bearer {token}", "X-Organization-ID": str(org_id)}


def add_member(org_id: int, prefix: str, role: str) -> tuple[int, int, dict[str, str]]:
    email = unique_email(prefix)
    user_id, token = register_account(email)
    db = SessionLocal()
    try:
        membership = OrganizationMembership(
            organization_id=org_id,
            user_id=user_id,
            role=role,
        )
        db.add(membership)
        db.commit()
        db.refresh(membership)
        membership_id = membership.id
    finally:
        db.close()
    return user_id, membership_id, {"Authorization": f"Bearer {token}", "X-Organization-ID": str(org_id)}


@contextmanager
def pause_once_after_query(
    sql_predicate,
    reached: Event,
    release: Event,
):
    fired = [False]

    def listener(conn, cursor, statement, parameters, context, executemany):
        if fired[0]:
            return
        if sql_predicate(statement.upper()):
            fired[0] = True
            reached.set()
            assert release.wait(timeout=10), "Timed out waiting for concurrent actor"

    event.listen(engine, "after_cursor_execute", listener)
    try:
        yield
    finally:
        event.remove(engine, "after_cursor_execute", listener)


# ---------------------------------------------------------------------------
# AUD-07A — Platform Admin promotion CLI TOCTOU tests
# ---------------------------------------------------------------------------


def test_aud07_cli_aborts_when_target_user_deactivated_during_confirmation_prompt():
    target_email = unique_email("aud07_cli_target")
    user_id, _ = register_account(target_email)
    outputs: list[str] = []

    def deactivate_during_prompt(_prompt: str) -> str:
        other_db = SessionLocal()
        try:
            u = other_db.get(User, user_id)
            u.is_active = False
            other_db.commit()
        finally:
            other_db.close()
        return "yes"

    code = promote_platform_admin(
        target_email,
        input_fn=deactivate_during_prompt,
        output_fn=outputs.append,
    )
    assert code == 1
    assert any("inactive" in line.lower() for line in outputs)

    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        assert user.is_active is False
        assert user.is_platform_admin is False
        # Re-activate and confirm normal promotion still works
        user.is_active = True
        db.commit()
    finally:
        db.close()

    ok_outputs: list[str] = []
    ok_code = promote_platform_admin(
        target_email,
        input_fn=lambda _: "yes",
        output_fn=ok_outputs.append,
    )
    assert ok_code == 0
    db = SessionLocal()
    try:
        assert db.get(User, user_id).is_platform_admin is True
    finally:
        db.close()


# ---------------------------------------------------------------------------
# AUD-07B & AUD-07C — Organization creation and request approval owner locking
# ---------------------------------------------------------------------------


def test_aud07_create_organization_locks_target_owner_and_rejects_deactivated_target():
    pa_id, _, pa_headers = create_platform_admin()
    target_email = unique_email("aud07_co_target")
    target_id, _ = register_account(target_email)
    org_name = f"Aud07 Create Org {uuid.uuid4().hex[:8]}"

    reached, release = Event(), Event()
    observed_for_share = [False]

    def record_for_share(conn, cursor, statement, parameters, context, executemany):
        upper = statement.upper()
        if "SELECT" in upper and "FROM USERS" in upper and "FOR SHARE" in upper:
            observed_for_share[0] = True

    def do_create() -> int:
        with TestClient(app) as local_client:
            return local_client.post(
                "/organizations/",
                json={"name": org_name, "owner_email": target_email},
                headers=pa_headers,
            ).status_code

    event.listen(engine, "after_cursor_execute", record_for_share)
    try:
        # Pause right after require_platform_admin loads the Platform Admin user (before target owner lookup)
        with pause_once_after_query(
            lambda stmt: "SELECT" in stmt and "FROM USERS" in stmt and "FOR SHARE" not in stmt,
            reached,
            release,
        ):
            with ThreadPoolExecutor(max_workers=1) as pool:
                fut = pool.submit(do_create)
                assert reached.wait(timeout=10)
                other_db = SessionLocal()
                try:
                    other_db.get(User, target_id).is_active = False
                    other_db.commit()
                finally:
                    other_db.close()
                release.set()
                status_code = fut.result(timeout=10)
    finally:
        event.remove(engine, "after_cursor_execute", record_for_share)

    assert observed_for_share[0] is True
    assert status_code == 400
    db = SessionLocal()
    try:
        assert db.query(Organization).filter(Organization.name == org_name).count() == 0
        assert (
            db.query(OrganizationMembership)
            .filter(OrganizationMembership.user_id == target_id)
            .count()
            == 0
        )
    finally:
        db.close()


def test_aud07_approve_organization_request_locks_requester_and_rejects_concurrent_deactivation():
    _, _, pa_headers = create_platform_admin()
    req_email = unique_email("aud07_ap_req")
    req_user_id, req_token = register_account(req_email)
    org_name = f"Aud07 Request Org {uuid.uuid4().hex[:8]}"

    created_req = client.post(
        "/organization-requests/",
        json={"organization_name": org_name, "justification": "Concurrency check"},
        headers={"Authorization": f"Bearer {req_token}"},
    )
    assert created_req.status_code == 201
    req_id = created_req.json()["id"]

    reached, release = Event(), Event()
    observed_for_share = [False]

    def record_for_share(conn, cursor, statement, parameters, context, executemany):
        upper = statement.upper()
        if "SELECT" in upper and "FROM USERS" in upper and "FOR SHARE" in upper:
            observed_for_share[0] = True

    def do_approve() -> int:
        with TestClient(app) as local_client:
            return local_client.post(
                f"/organization-requests/{req_id}/approve",
                json={"review_note": "Approved"},
                headers=pa_headers,
            ).status_code

    event.listen(engine, "after_cursor_execute", record_for_share)
    try:
        # Pause right after _lock_request locks organization_requests FOR UPDATE
        with pause_once_after_query(
            lambda stmt: "SELECT" in stmt and "FROM ORGANIZATION_REQUESTS" in stmt and "FOR UPDATE" in stmt,
            reached,
            release,
        ):
            with ThreadPoolExecutor(max_workers=1) as pool:
                fut = pool.submit(do_approve)
                assert reached.wait(timeout=10)
                other_db = SessionLocal()
                try:
                    other_db.get(User, req_user_id).is_active = False
                    other_db.commit()
                finally:
                    other_db.close()
                release.set()
                approve_status = fut.result(timeout=10)
    finally:
        event.remove(engine, "after_cursor_execute", record_for_share)

    assert observed_for_share[0] is True
    assert approve_status == 409
    db = SessionLocal()
    try:
        assert db.query(Organization).filter(Organization.name == org_name).count() == 0
        req_row = db.get(OrganizationRequest, req_id)
        assert req_row.status == "pending" and req_row.organization_id is None
    finally:
        db.close()


# ---------------------------------------------------------------------------
# AUD-07D — Membership mutation caller deactivation after dependency check
# ---------------------------------------------------------------------------


def test_aud07_membership_mutations_reject_caller_deactivated_after_dependency_check():
    owner_id, org_id, owner_headers = register_org_owner("aud07_mm_owner")
    admin_id, admin_mid, admin_headers = add_member(org_id, "aud07_mm_admin", "admin")
    rec_id, rec_mid, rec_headers = add_member(org_id, "aud07_mm_rec", "recruiter")

    def run_with_caller_deactivation(caller_uid: int, request_fn) -> int:
        reached, release = Event(), Event()
        with pause_once_after_query(
            lambda stmt: "SELECT" in stmt and "FROM ORGANIZATION_MEMBERSHIPS" in stmt and "FOR UPDATE" not in stmt,
            reached,
            release,
        ):
            with ThreadPoolExecutor(max_workers=1) as pool:
                fut = pool.submit(request_fn)
                assert reached.wait(timeout=10)
                other_db = SessionLocal()
                try:
                    other_db.get(User, caller_uid).is_active = False
                    other_db.commit()
                finally:
                    other_db.close()
                release.set()
                status_code = fut.result(timeout=10)

        # Reactivate caller for subsequent sub-checks
        other_db = SessionLocal()
        try:
            other_db.get(User, caller_uid).is_active = True
            other_db.commit()
        finally:
            other_db.close()
        return status_code

    # 1. transfer_ownership
    st_tr = run_with_caller_deactivation(
        owner_id,
        lambda: TestClient(app).post(
            f"/organizations/{org_id}/transfer-ownership",
            json={"new_owner_user_id": admin_id},
            headers=owner_headers,
        ).status_code,
    )
    assert st_tr == 401

    # 2. leave_organization
    st_lv = run_with_caller_deactivation(
        rec_id,
        lambda: TestClient(app).delete(
            f"/organizations/{org_id}/leave",
            headers=rec_headers,
        ).status_code,
    )
    assert st_lv == 401

    # 3. update_member_role
    st_ur = run_with_caller_deactivation(
        admin_id,
        lambda: TestClient(app).patch(
            f"/organizations/{org_id}/members/{rec_mid}",
            params={"role": "viewer"},
            headers=admin_headers,
        ).status_code,
    )
    assert st_ur == 401

    # 4. remove_member
    st_rm = run_with_caller_deactivation(
        admin_id,
        lambda: TestClient(app).delete(
            f"/organizations/{org_id}/members/{rec_mid}",
            headers=admin_headers,
        ).status_code,
    )
    assert st_rm == 401

    # Verify database memberships remained completely untouched
    db = SessionLocal()
    try:
        roles = {
            m.user_id: m.role
            for m in db.query(OrganizationMembership)
            .filter(OrganizationMembership.organization_id == org_id)
            .all()
        }
        assert roles == {owner_id: "owner", admin_id: "admin", rec_id: "recruiter"}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# AUD-09 — Membership self-action checks & role hierarchy preservation
# ---------------------------------------------------------------------------


def test_aud09_member_self_role_change_and_self_removal_validation_and_hierarchy():
    owner_id, org_id, owner_headers = register_org_owner("aud09_owner")
    admin1_id, admin1_mid, admin1_headers = add_member(org_id, "aud09_admin1", "admin")
    admin2_id, admin2_mid, _ = add_member(org_id, "aud09_admin2", "admin")
    rec_id, rec_mid, _ = add_member(org_id, "aud09_rec", "recruiter")

    members = client.get(f"/organizations/{org_id}/members", headers=owner_headers).json()
    owner_mid = next(m["id"] for m in members if m["user_id"] == owner_id)

    # 1. Admin attempting to change their own role -> 400 (not misleading 403 admin-vs-admin)
    self_role_res = client.patch(
        f"/organizations/{org_id}/members/{admin1_mid}",
        params={"role": "recruiter"},
        headers=admin1_headers,
    )
    assert self_role_res.status_code == 400
    assert self_role_res.json()["detail"] == "You cannot change your own organization role"

    # 2. Admin attempting to remove themselves via member-removal endpoint -> 400
    self_rm_res = client.delete(
        f"/organizations/{org_id}/members/{admin1_mid}",
        headers=admin1_headers,
    )
    assert self_rm_res.status_code == 400
    assert (
        self_rm_res.json()["detail"]
        == "Use a different organization owner or admin to remove your membership"
    )

    # 3. Admin attempting to change or remove ANOTHER admin -> still 403 Forbidden
    other_admin_role = client.patch(
        f"/organizations/{org_id}/members/{admin2_mid}",
        params={"role": "recruiter"},
        headers=admin1_headers,
    )
    assert other_admin_role.status_code == 403
    assert other_admin_role.json()["detail"] == "Admins cannot change another admin's role"

    other_admin_rm = client.delete(
        f"/organizations/{org_id}/members/{admin2_mid}",
        headers=admin1_headers,
    )
    assert other_admin_rm.status_code == 403
    assert other_admin_rm.json()["detail"] == "Admins cannot remove another admin"

    # 4. Owner attempting to change own role -> 400; owner attempting self-removal -> 409
    owner_self_role = client.patch(
        f"/organizations/{org_id}/members/{owner_mid}",
        params={"role": "admin"},
        headers=owner_headers,
    )
    assert owner_self_role.status_code == 400
    assert owner_self_role.json()["detail"] == "The organization owner role cannot be changed"

    owner_self_rm = client.delete(
        f"/organizations/{org_id}/members/{owner_mid}",
        headers=owner_headers,
    )
    assert owner_self_rm.status_code == 409
    assert (
        owner_self_rm.json()["detail"]
        == "Transfer organization ownership before removing the owner"
    )

    # 5. Valid admin role update on recruiter (query param contract preserved) and admin leave succeed
    valid_patch = client.patch(
        f"/organizations/{org_id}/members/{rec_mid}",
        params={"role": "viewer"},
        headers=admin1_headers,
    )
    assert valid_patch.status_code == 200
    assert valid_patch.json()["role"] == "viewer"

    valid_leave = client.delete(f"/organizations/{org_id}/leave", headers=admin1_headers)
    assert valid_leave.status_code == 200
    assert valid_leave.json() == {"organization_id": org_id, "left": True}
