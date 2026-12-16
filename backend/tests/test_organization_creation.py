from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import event, func
from sqlalchemy.exc import IntegrityError

from app.core.security import create_access_token, hash_password
from app.database import SessionLocal, engine
from app.models.models import Organization, OrganizationMembership, User
from main import app
from tests.org_helpers import provision_owner_organization, unique_email


client = TestClient(app)
PASSWORD = "OrgT4-Strong-Password-123!"


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def create_user(
    email: str,
    *,
    is_active: bool = True,
    is_platform_admin: bool = False,
    legacy_role: str = "recruiter",
) -> tuple[int, str]:
    db = SessionLocal()
    try:
        user = User(
            email=email,
            hashed_password=hash_password(PASSWORD),
            full_name="Org T4 User",
            role=legacy_role,
            is_active=is_active,
            is_platform_admin=is_platform_admin,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        user_id = user.id
    finally:
        db.close()
    return user_id, create_access_token({"sub": email})


def register_user_with_workspace(email: str) -> tuple[str, int]:
    response = client.post("/auth/register", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    org_id = provision_owner_organization(email)
    return token, org_id


# ---------------------------------------------------------------------------
# A. Authorization matrix & self-serve 1-org ownership limit
# ---------------------------------------------------------------------------


def test_create_organization_authorization_and_ownership_limit_matrix():
    # Unauthenticated & invalid token -> 401
    assert client.post("/organizations/", json={"name": "Unauth Org"}).status_code == 401
    assert client.get("/organizations/quota").status_code == 401
    assert (
        client.post(
            "/organizations/",
            json={"name": "Bad Token Org"},
            headers={"Authorization": "Bearer invalid-token"},
        ).status_code
        == 401
    )

    # Inactive normal user & inactive Platform Admin -> 401
    _, inactive_token = create_user(unique_email("t4_inactive"), is_active=False)
    _, inactive_pa_token = create_user(
        unique_email("t4_inactive_pa"), is_active=False, is_platform_admin=True
    )
    assert client.post(
        "/organizations/", json={"name": "Inactive Org"}, headers=auth_headers(inactive_token)
    ).status_code == 401
    assert client.post(
        "/organizations/", json={"name": "Inactive PA Org"}, headers=auth_headers(inactive_pa_token)
    ).status_code == 401
    assert client.get("/organizations/quota", headers=auth_headers(inactive_token)).status_code == 401

    # Active normal user (0 owned orgs) -> 201 on first, 403 on second
    normal_id, normal_token = create_user(unique_email("t4_normal"))
    quota_before = client.get("/organizations/quota", headers=auth_headers(normal_token))
    assert quota_before.status_code == 200, quota_before.text
    assert quota_before.json() == {
        "owned_count": 0,
        "max_owned": 1,
        "remaining": 1,
        "is_exempt": False,
        "can_create": True,
    }

    first = client.post(
        "/organizations/", json={"name": "Normal First Org"}, headers=auth_headers(normal_token)
    )
    assert first.status_code == 201, first.text
    assert first.json()["name"] == "Normal First Org"
    assert first.json()["role"] == "owner"

    quota_after = client.get("/organizations/quota", headers=auth_headers(normal_token))
    assert quota_after.status_code == 200
    assert quota_after.json() == {
        "owned_count": 1,
        "max_owned": 1,
        "remaining": 0,
        "is_exempt": False,
        "can_create": False,
    }

    second = client.post(
        "/organizations/", json={"name": "Normal Second Org"}, headers=auth_headers(normal_token)
    )
    assert second.status_code == 403
    assert "limit" in second.json()["detail"].lower()

    # Suspended owned organization still counts toward the 1-org limit
    first_org_id = first.json()["id"]
    _, pa_token = create_user(unique_email("t4_pa"), is_platform_admin=True)
    suspend_res = client.post(
        f"/organizations/{first_org_id}/suspend",
        headers=auth_headers(pa_token),
    )
    assert suspend_res.status_code == 200, suspend_res.text

    quota_suspended = client.get("/organizations/quota", headers=auth_headers(normal_token))
    assert quota_suspended.json()["owned_count"] == 1
    assert quota_suspended.json()["can_create"] is False
    assert (
        client.post(
            "/organizations/",
            json={"name": "Blocked While Suspended"},
            headers=auth_headers(normal_token),
        ).status_code
        == 403
    )

    # Regular user with owner_email -> 403 even if they own 0 orgs
    _, zero_token = create_user(unique_email("t4_zero_assign"))
    assign_attempt = client.post(
        "/organizations/",
        json={"name": "Unauthorized Assign", "owner_email": unique_email("t4_any")},
        headers=auth_headers(zero_token),
    )
    assert assign_attempt.status_code == 403

    # Active org admin (even with legacy users.role='admin'), recruiter, viewer (non-owner) -> CAN create 1 org, then blocked on 2nd
    _, shared_org_id = register_user_with_workspace(unique_email("t4_shared_owner"))
    for org_role, legacy in (("admin", "admin"), ("recruiter", "recruiter"), ("viewer", "viewer")):
        uid, member_token = create_user(
            unique_email(f"t4_{org_role}"), legacy_role=legacy
        )
        db = SessionLocal()
        try:
            db.add(OrganizationMembership(organization_id=shared_org_id, user_id=uid, role=org_role))
            db.commit()
        finally:
            db.close()

        member_quota = client.get("/organizations/quota", headers=auth_headers(member_token))
        assert member_quota.json()["owned_count"] == 0
        assert member_quota.json()["can_create"] is True

        created_by_member = client.post(
            "/organizations/",
            json={"name": f"{org_role.title()} Own Org"},
            headers=auth_headers(member_token),
        )
        assert created_by_member.status_code == 201, created_by_member.text
        assert (
            client.post(
                "/organizations/",
                json={"name": f"{org_role.title()} Second Org"},
                headers=auth_headers(member_token),
            ).status_code
            == 403
        )

    # Active Platform Admin -> exempt, can create multiple orgs
    pa_quota = client.get("/organizations/quota", headers=auth_headers(pa_token))
    assert pa_quota.status_code == 200
    assert pa_quota.json() == {
        "owned_count": 0,
        "max_owned": 1,
        "remaining": None,
        "is_exempt": True,
        "can_create": True,
    }
    created1 = client.post(
        "/organizations/", json={"name": "PA Created Org 1"}, headers=auth_headers(pa_token)
    )
    created2 = client.post(
        "/organizations/", json={"name": "PA Created Org 2"}, headers=auth_headers(pa_token)
    )
    assert created1.status_code == 201, created1.text
    assert created2.status_code == 201, created2.text
    assert created1.json()["role"] == "owner"

    # Org owner who ALSO has is_platform_admin=True -> exempt -> 201
    dual_email = unique_email("t4_dual")
    dual_token, _ = register_user_with_workspace(dual_email)
    db = SessionLocal()
    try:
        dual_user = db.query(User).filter(func.lower(User.email) == dual_email).one()
        dual_user.is_platform_admin = True
        db.commit()
    finally:
        db.close()
    dual_created = client.post(
        "/organizations/", json={"name": "Dual PA Org"}, headers=auth_headers(dual_token)
    )
    assert dual_created.status_code == 201, dual_created.text
    assert normal_id > 0


# ---------------------------------------------------------------------------
# B. Initial owner assignment, limit enforcement & slot freeing
# ---------------------------------------------------------------------------


def test_platform_admin_assigns_owner_within_limit_and_rejects_over_limit_regular_user():
    pa_id, pa_token = create_user(unique_email("t4_pa_assign"), is_platform_admin=True)

    # 1. Target regular user with 0 owned orgs succeeds (case/whitespace normalized)
    target_email = unique_email("t4_target_zero")
    _, target_token = create_user(target_email)

    resp = client.post(
        "/organizations/",
        json={
            "name": "  Assigned Org  ",
            "owner_email": f"  {target_email.upper()}  ",
        },
        headers=auth_headers(pa_token),
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    new_org_id = body["id"]
    assert body["name"] == "Assigned Org"
    assert body["role"] == "owner"
    assert body["created_at"]

    db = SessionLocal()
    try:
        org = db.get(Organization, new_org_id)
        assert org is not None
        assert org.created_by == pa_id
        target_user = db.query(User).filter(func.lower(User.email) == target_email).one()
        assert target_user.is_platform_admin is False
        memberships = (
            db.query(OrganizationMembership)
            .filter(OrganizationMembership.organization_id == new_org_id)
            .all()
        )
        assert len(memberships) == 1
        assert memberships[0].user_id == target_user.id
        assert memberships[0].role == "owner"
    finally:
        db.close()

    # 2. Assigning a SECOND org to the same regular user -> 403 and no org created
    blocked_name = f"Blocked Second Assigned {uuid.uuid4().hex}"
    second_resp = client.post(
        "/organizations/",
        json={"name": blocked_name, "owner_email": target_email},
        headers=auth_headers(pa_token),
    )
    assert second_resp.status_code == 403
    assert "limit" in second_resp.json()["detail"].lower()
    db = SessionLocal()
    try:
        assert db.query(Organization).filter(Organization.name == blocked_name).first() is None
    finally:
        db.close()

    # 3. Deleting the user's owned organization frees their slot
    del_resp = client.request(
        "DELETE",
        f"/organizations/{new_org_id}",
        json={"confirm_name": "Assigned Org"},
        headers={**auth_headers(target_token), "X-Organization-ID": str(new_org_id)},
    )
    assert del_resp.status_code == 200, del_resp.text

    quota_freed = client.get("/organizations/quota", headers=auth_headers(target_token))
    assert quota_freed.json()["owned_count"] == 0
    assert quota_freed.json()["can_create"] is True

    recreated = client.post(
        "/organizations/",
        json={"name": "Recreated After Delete"},
        headers=auth_headers(target_token),
    )
    assert recreated.status_code == 201, recreated.text

    # 4. Platform Admin target remains exempt from the ownership limit
    pa_target_email = unique_email("t4_pa_target")
    _, _ = create_user(pa_target_email, is_platform_admin=True)
    for idx in (1, 2):
        r = client.post(
            "/organizations/",
            json={"name": f"PA Target Org {idx}", "owner_email": pa_target_email},
            headers=auth_headers(pa_token),
        )
        assert r.status_code == 201, r.text


def test_platform_admin_omitting_owner_email_defaults_to_creator_as_owner():
    pa_id, pa_token = create_user(unique_email("t4_pa_default"), is_platform_admin=True)
    resp = client.post(
        "/organizations/",
        json={"name": "Default Owner Org"},
        headers=auth_headers(pa_token),
    )
    assert resp.status_code == 201, resp.text
    org_id = resp.json()["id"]

    db = SessionLocal()
    try:
        org = db.get(Organization, org_id)
        assert org is not None and org.created_by == pa_id
        memberships = (
            db.query(OrganizationMembership)
            .filter(OrganizationMembership.organization_id == org_id)
            .all()
        )
        assert len(memberships) == 1
        assert memberships[0].user_id == pa_id
        assert memberships[0].role == "owner"
    finally:
        db.close()


def test_create_organization_rejects_nonexistent_inactive_wildcard_and_invalid_owner_email():
    _, pa_token = create_user(unique_email("t4_pa_validate"), is_platform_admin=True)

    # 1. Nonexistent owner_email -> 404, no user or org created
    missing_email = unique_email("t4_missing_owner")
    org_name_missing = f"Missing Owner Org {uuid.uuid4().hex}"
    missing_resp = client.post(
        "/organizations/",
        json={"name": org_name_missing, "owner_email": missing_email},
        headers=auth_headers(pa_token),
    )
    assert missing_resp.status_code == 404
    db = SessionLocal()
    try:
        assert db.query(User).filter(func.lower(User.email) == missing_email).first() is None
        assert db.query(Organization).filter(Organization.name == org_name_missing).first() is None
    finally:
        db.close()

    # 2. LIKE wildcard in owner_email must NOT match an unrelated existing user
    tag = uuid.uuid4().hex
    create_user(f"wildx{tag}@example.com", is_active=True)
    for wildcard_email in (f"wild_{tag}@example.com", f"wild%{tag}@example.com"):
        wc_resp = client.post(
            "/organizations/",
            json={"name": f"Wildcard Org {tag}", "owner_email": wildcard_email},
            headers=auth_headers(pa_token),
        )
        assert wc_resp.status_code == 404

    # 3. Inactive owner_email -> 400, no org or membership created
    inactive_email = unique_email("t4_inactive_owner")
    inactive_id, _ = create_user(inactive_email, is_active=False)
    org_name_inactive = f"Inactive Owner Org {uuid.uuid4().hex}"
    inactive_resp = client.post(
        "/organizations/",
        json={"name": org_name_inactive, "owner_email": inactive_email},
        headers=auth_headers(pa_token),
    )
    assert inactive_resp.status_code == 400
    db = SessionLocal()
    try:
        assert db.query(Organization).filter(Organization.name == org_name_inactive).first() is None
        assert (
            db.query(OrganizationMembership)
            .filter(OrganizationMembership.user_id == inactive_id)
            .count()
            == 0
        )
    finally:
        db.close()

    # 4. Blank owner_email & extra privileged fields -> 422
    assert (
        client.post(
            "/organizations/",
            json={"name": "Blank Email Org", "owner_email": "   "},
            headers=auth_headers(pa_token),
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/organizations/",
            json={"name": "Extra Field Org", "is_platform_admin": True},
            headers=auth_headers(pa_token),
        ).status_code
        == 422
    )


# ---------------------------------------------------------------------------
# C. Concurrency & transaction atomicity tests
# ---------------------------------------------------------------------------


def test_concurrent_self_serve_organization_creation_enforces_single_org_limit():
    user_id, token = create_user(unique_email("t4_concurrent_self"))
    barrier = Barrier(2)

    def do_create(idx: int) -> int:
        with TestClient(app) as local_client:
            barrier.wait(timeout=10)
            return local_client.post(
                "/organizations/",
                json={"name": f"Concurrent Self Org {idx}"},
                headers=auth_headers(token),
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(do_create, 1)
        f2 = pool.submit(do_create, 2)
        statuses = sorted((f1.result(timeout=10), f2.result(timeout=10)))

    assert statuses == [201, 403]

    db = SessionLocal()
    try:
        owned_count = (
            db.query(OrganizationMembership)
            .filter(
                OrganizationMembership.user_id == user_id,
                OrganizationMembership.role == "owner",
            )
            .count()
        )
        assert owned_count == 1
    finally:
        db.close()


def test_membership_failure_rolls_back_organization_creation():
    _, pa_token = create_user(unique_email("t4_pa_rollback_m"), is_platform_admin=True)
    org_name = f"Rollback Membership Org {uuid.uuid4().hex}"
    no_raise_client = TestClient(app, raise_server_exceptions=False)

    def fail_membership_insert(conn, cursor, statement, parameters, context, executemany):
        if "INSERT INTO organization_memberships" in statement:
            raise IntegrityError(statement, parameters, Exception("simulated membership failure"))

    event.listen(engine, "before_cursor_execute", fail_membership_insert)
    try:
        resp = no_raise_client.post(
            "/organizations/",
            json={"name": org_name},
            headers=auth_headers(pa_token),
        )
        assert resp.status_code == 500
    finally:
        event.remove(engine, "before_cursor_execute", fail_membership_insert)

    db = SessionLocal()
    try:
        assert db.query(Organization).filter(Organization.name == org_name).first() is None
    finally:
        db.close()


def test_organization_failure_leaves_no_membership():
    pa_id, pa_token = create_user(unique_email("t4_pa_rollback_o"), is_platform_admin=True)
    org_name = f"Rollback Org Failure {uuid.uuid4().hex}"
    no_raise_client = TestClient(app, raise_server_exceptions=False)

    def fail_org_insert(conn, cursor, statement, parameters, context, executemany):
        if "INSERT INTO organizations" in statement:
            raise IntegrityError(statement, parameters, Exception("simulated org insert failure"))

    event.listen(engine, "before_cursor_execute", fail_org_insert)
    try:
        resp = no_raise_client.post(
            "/organizations/",
            json={"name": org_name},
            headers=auth_headers(pa_token),
        )
        assert resp.status_code == 500
    finally:
        event.remove(engine, "before_cursor_execute", fail_org_insert)

    db = SessionLocal()
    try:
        assert db.query(Organization).filter(Organization.name == org_name).first() is None
        assert (
            db.query(OrganizationMembership)
            .filter(OrganizationMembership.user_id == pa_id)
            .count()
            == 0
        )
    finally:
        db.close()
