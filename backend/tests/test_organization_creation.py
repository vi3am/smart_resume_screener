import uuid

from fastapi.testclient import TestClient
import pytest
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
# A. Authorization matrix
# ---------------------------------------------------------------------------


def test_create_organization_authorization_matrix():
    # Unauthenticated & invalid token -> 401
    assert client.post("/organizations/", json={"name": "Unauth Org"}).status_code == 401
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

    # Active normal user (no org membership) -> 403
    _, normal_token = create_user(unique_email("t4_normal"))
    assert client.post(
        "/organizations/", json={"name": "Normal Org"}, headers=auth_headers(normal_token)
    ).status_code == 403

    # Active org owner -> 403
    owner_token, org_id = register_user_with_workspace(unique_email("t4_owner"))
    assert client.post(
        "/organizations/", json={"name": "Owner Org"}, headers=auth_headers(owner_token)
    ).status_code == 403

    # Active org admin (also with legacy users.role='admin'), recruiter, viewer -> 403
    for org_role, legacy in (("admin", "admin"), ("recruiter", "recruiter"), ("viewer", "viewer")):
        uid, member_token = create_user(
            unique_email(f"t4_{org_role}"), legacy_role=legacy
        )
        db = SessionLocal()
        try:
            db.add(OrganizationMembership(organization_id=org_id, user_id=uid, role=org_role))
            db.commit()
        finally:
            db.close()
        assert (
            client.post(
                "/organizations/",
                json={"name": f"Denied {org_role} Org"},
                headers=auth_headers(member_token),
            ).status_code
            == 403
        )

    # Active Platform Admin -> 201
    _, pa_token = create_user(unique_email("t4_pa"), is_platform_admin=True)
    created = client.post(
        "/organizations/", json={"name": "PA Created Org"}, headers=auth_headers(pa_token)
    )
    assert created.status_code == 201, created.text
    assert created.json()["name"] == "PA Created Org"
    assert created.json()["role"] == "owner"

    # Org owner who ALSO has is_platform_admin=True -> 201 (via Platform Admin flag)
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


# ---------------------------------------------------------------------------
# B. Initial owner assignment & validation
# ---------------------------------------------------------------------------


def test_platform_admin_assigns_explicit_existing_active_owner_with_normalization():
    pa_id, pa_token = create_user(unique_email("t4_pa_assign"), is_platform_admin=True)

    # Existing active user who already owns their personal workspace
    target_email = unique_email("t4_target_owner")
    target_token, existing_workspace_id = register_user_with_workspace(target_email)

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
        # Target user is NOT promoted to Platform Admin
        assert target_user.is_platform_admin is False

        # Exactly one initial membership exists, assigned to target_user as owner; PA is not a member
        memberships = (
            db.query(OrganizationMembership)
            .filter(OrganizationMembership.organization_id == new_org_id)
            .all()
        )
        assert len(memberships) == 1
        assert memberships[0].user_id == target_user.id
        assert memberships[0].role == "owner"

        # Existing personal workspace membership is preserved untouched
        existing_membership = (
            db.query(OrganizationMembership)
            .filter(
                OrganizationMembership.organization_id == existing_workspace_id,
                OrganizationMembership.user_id == target_user.id,
            )
            .one()
        )
        assert existing_membership.role == "owner"
    finally:
        db.close()

    # Target user sees both their existing workspace and the newly assigned org in /auth/me
    me = client.get("/auth/me", headers=auth_headers(target_token)).json()
    org_roles = {o["id"]: o["role"] for o in me["organizations"]}
    assert org_roles[existing_workspace_id] == "owner"
    assert org_roles[new_org_id] == "owner"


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
# C. Transaction atomicity & rollback tests
# ---------------------------------------------------------------------------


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
