from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import func

from app.core.security import hash_password
from app.database import SessionLocal
from app.models.models import (
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    User,
)
from main import app
from tests.org_helpers import provision_owner_organization, unique_email


client = TestClient(app)
PASSWORD = "OrgT5-Strong-Password-123!"


def auth_headers(token: str, org_id: int | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if org_id is not None:
        headers["X-Organization-ID"] = str(org_id)
    return headers


# ---------------------------------------------------------------------------
# A. Registration tests
# ---------------------------------------------------------------------------


def test_public_registration_creates_only_user_and_zero_orgs_or_memberships():
    email = unique_email("t5_register_only")
    db = SessionLocal()
    try:
        orgs_before = db.query(Organization).count()
        memberships_before = db.query(OrganizationMembership).count()
    finally:
        db.close()

    resp = client.post(
        "/auth/register",
        json={"email": f"  {email.upper()}  ", "password": PASSWORD, "full_name": "New Account"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body.keys()) == {"access_token", "token_type"}
    assert body["token_type"] == "bearer"
    assert resp.cookies.get("refresh_token")

    db = SessionLocal()
    try:
        users = db.query(User).filter(func.lower(User.email) == email).all()
        assert len(users) == 1
        user = users[0]
        assert user.email == email
        assert user.full_name == "New Account"
        assert user.hashed_password != PASSWORD and user.hashed_password.startswith("$2b$")
        assert user.is_active is True
        assert user.is_platform_admin is False

        assert db.query(Organization).filter(Organization.created_by == user.id).count() == 0
        assert (
            db.query(OrganizationMembership)
            .filter(OrganizationMembership.user_id == user.id)
            .count()
            == 0
        )
        assert db.query(Organization).count() == orgs_before
        assert db.query(OrganizationMembership).count() == memberships_before
    finally:
        db.close()

    # Duplicate normalized email rejected without creating extra records
    dup = client.post("/auth/register", json={"email": email.upper(), "password": PASSWORD})
    assert dup.status_code == 400
    assert dup.json() == {"detail": "Email already registered"}

    # Strict schema validation and password checks remain enforced
    assert (
        client.post(
            "/auth/register",
            json={"email": unique_email("t5_extra"), "password": PASSWORD, "role": "owner"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/auth/register",
            json={"email": unique_email("t5_short"), "password": "short"},
        ).status_code
        == 422
    )


# ---------------------------------------------------------------------------
# B. Zero-organization authentication tests
# ---------------------------------------------------------------------------


def test_zero_organization_user_can_login_me_refresh_logout_and_respects_inactive():
    email = unique_email("t5_zero_org_auth")
    reg = client.post("/auth/register", json={"email": email, "password": PASSWORD})
    assert reg.status_code == 200, reg.text

    # Login works and returns access token + refresh cookie
    session_client = TestClient(app, base_url="https://testserver")
    login = session_client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    initial_refresh = login.cookies.get("refresh_token")
    assert initial_refresh

    # GET /auth/me returns empty organizations list and accurate profile
    me = session_client.get("/auth/me", headers=auth_headers(token))
    assert me.status_code == 200, me.text
    me_body = me.json()
    assert me_body["email"] == email
    assert me_body["is_active"] is True
    assert me_body["is_platform_admin"] is False
    assert me_body["organizations"] == []

    # GET /organizations/ returns empty list
    orgs = session_client.get("/organizations/", headers=auth_headers(token))
    assert orgs.status_code == 200
    assert orgs.json() == []

    # Refresh token rotation works for zero-org user
    refreshed = session_client.post("/auth/refresh")
    assert refreshed.status_code == 200, refreshed.text
    new_token = refreshed.json()["access_token"]
    assert session_client.get("/auth/me", headers=auth_headers(new_token)).status_code == 200

    # Logout revokes refresh session
    logged_out = session_client.post("/auth/logout")
    assert logged_out.status_code == 200
    assert logged_out.json() == {"revoked": True}
    session_client.cookies.set("refresh_token", initial_refresh)
    assert session_client.post("/auth/refresh").status_code == 401

    # Inactive-account enforcement still applies to zero-org user
    db = SessionLocal()
    try:
        user = db.query(User).filter(func.lower(User.email) == email).one()
        user.is_active = False
        db.commit()
    finally:
        db.close()

    assert session_client.get("/auth/me", headers=auth_headers(new_token)).status_code == 401
    assert (
        session_client.post("/auth/login", json={"email": email, "password": PASSWORD}).status_code
        == 401
    )


# ---------------------------------------------------------------------------
# C. Organization authorization tests for zero-org users
# ---------------------------------------------------------------------------


def test_zero_organization_user_cannot_access_org_resources_or_create_orgs():
    # Set up an existing organization with an owner and a job
    owner_email = unique_email("t5_existing_owner")
    owner_token = client.post(
        "/auth/register", json={"email": owner_email, "password": PASSWORD}
    ).json()["access_token"]
    existing_org_id = provision_owner_organization(owner_email, name="Existing Protected Org")
    job_resp = client.post(
        "/jobs/",
        json={
            "title": "Protected Role",
            "description": "Only members of Existing Protected Org can access this.",
            "required_skills": ["python"],
            "min_years_experience": 1,
            "min_education_level": "bachelor",
        },
        headers=auth_headers(owner_token, existing_org_id),
    )
    assert job_resp.status_code == 200, job_resp.text
    job_id = job_resp.json()["id"]

    # Register a new public user with zero organizations
    zero_email = unique_email("t5_zero_org_denied")
    zero_token = client.post(
        "/auth/register", json={"email": zero_email, "password": PASSWORD}
    ).json()["access_token"]

    # Without X-Organization-ID: header-based routes return 400; path-based routes return 403
    no_header = auth_headers(zero_token)
    assert client.get("/jobs/", headers=no_header).status_code == 400
    assert client.get(f"/jobs/{job_id}", headers=no_header).status_code == 400
    assert (
        client.post(
            "/jobs/",
            json={"title": "Blocked", "description": "No org membership"},
            headers=no_header,
        ).status_code
        == 400
    )
    assert client.get(f"/organizations/{existing_org_id}/members", headers=no_header).status_code == 403
    assert client.get(f"/organizations/{existing_org_id}/invitations", headers=no_header).status_code == 403

    # With another organization's X-Organization-ID: all routes return 403 (non-member)
    wrong_org_headers = auth_headers(zero_token, existing_org_id)
    assert client.get("/jobs/", headers=wrong_org_headers).status_code == 403
    assert client.get(f"/jobs/{job_id}", headers=wrong_org_headers).status_code == 403
    assert (
        client.post(
            "/jobs/",
            json={"title": "Blocked", "description": "No org membership"},
            headers=wrong_org_headers,
        ).status_code
        == 403
    )
    assert (
        client.get(f"/organizations/{existing_org_id}/members", headers=wrong_org_headers).status_code
        == 403
    )
    assert (
        client.get(
            f"/organizations/{existing_org_id}/invitations", headers=wrong_org_headers
        ).status_code
        == 403
    )

    # Cannot assign an owner_email as a regular user, and is bound by the 1-org ownership limit
    assert (
        client.post(
            "/organizations/",
            json={"name": "Unauthorized Owner Assign", "owner_email": owner_email},
            headers=auth_headers(zero_token),
        ).status_code
        == 403
    )
    first_self_org = client.post(
        "/organizations/",
        json={"name": "Zero User First Org"},
        headers=auth_headers(zero_token),
    )
    assert first_self_org.status_code == 201, first_self_org.text
    assert (
        client.post(
            "/organizations/",
            json={"name": "Zero User Second Org"},
            headers=auth_headers(zero_token),
        ).status_code
        == 403
    )

    # Existing member still retains full access
    assert client.get(f"/jobs/{job_id}", headers=auth_headers(owner_token, existing_org_id)).status_code == 200


# ---------------------------------------------------------------------------
# D. Invitation integration tests (new user & existing user)
# ---------------------------------------------------------------------------


def test_invitation_flow_for_newly_registered_and_existing_zero_org_users():
    owner_email = unique_email("t5_inv_owner")
    owner_token = client.post(
        "/auth/register", json={"email": owner_email, "password": PASSWORD}
    ).json()["access_token"]
    org_id = provision_owner_organization(owner_email, name="Hiring Team Org")
    owner_headers = auth_headers(owner_token, org_id)

    # 1. Owner invites an email BEFORE the user registers
    new_user_email = unique_email("t5_new_invitee")
    invite_resp = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": new_user_email, "role": "recruiter"},
        headers=owner_headers,
    )
    assert invite_resp.status_code == 201, invite_resp.text
    invite_token = invite_resp.json()["token"]

    # 2. User registers -> still zero memberships and denied org access
    reg_token = client.post(
        "/auth/register", json={"email": new_user_email, "password": PASSWORD}
    ).json()["access_token"]
    assert client.get("/auth/me", headers=auth_headers(reg_token)).json()["organizations"] == []
    assert client.get("/jobs/", headers=auth_headers(reg_token, org_id)).status_code == 403

    # 3. Wrong-email newly registered user cannot accept the invitation
    wrong_email = unique_email("t5_wrong_user")
    wrong_token = client.post(
        "/auth/register", json={"email": wrong_email, "password": PASSWORD}
    ).json()["access_token"]
    assert (
        client.post(
            "/organizations/invitations/accept",
            json={"token": invite_token},
            headers=auth_headers(wrong_token),
        ).status_code
        == 403
    )
    assert client.get("/auth/me", headers=auth_headers(wrong_token)).json()["organizations"] == []

    # 4. Invited user accepts -> membership created with invited role & /auth/me updated
    accepted = client.post(
        "/organizations/invitations/accept",
        json={"token": invite_token},
        headers=auth_headers(reg_token),
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json() == {"organization_id": org_id, "role": "recruiter"}

    me_after = client.get("/auth/me", headers=auth_headers(reg_token)).json()
    assert me_after["organizations"] == [
        {"id": org_id, "name": "Hiring Team Org", "role": "recruiter", "status": "active"}
    ]
    assert client.get("/jobs/", headers=auth_headers(reg_token, org_id)).status_code == 200

    # 5. Single-use: replaying the same token fails
    assert (
        client.post(
            "/organizations/invitations/accept",
            json={"token": invite_token},
            headers=auth_headers(reg_token),
        ).status_code
        == 400
    )

    # 6. Expired invitation cannot be accepted by a newly registered user
    expired_email = unique_email("t5_expired_invitee")
    expired_invite = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": expired_email, "role": "viewer"},
        headers=owner_headers,
    )
    assert expired_invite.status_code == 201
    db = SessionLocal()
    try:
        inv = db.get(OrganizationInvitation, expired_invite.json()["id"])
        inv.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
        db.commit()
    finally:
        db.close()

    expired_token = client.post(
        "/auth/register", json={"email": expired_email, "password": PASSWORD}
    ).json()["access_token"]
    assert (
        client.post(
            "/organizations/invitations/accept",
            json={"token": expired_invite.json()["token"]},
            headers=auth_headers(expired_token),
        ).status_code
        == 400
    )
    assert client.get("/auth/me", headers=auth_headers(expired_token)).json()["organizations"] == []

    # 7. Already-registered zero-org user can accept a subsequently created invitation
    existing_zero_email = unique_email("t5_existing_zero")
    existing_zero_token = client.post(
        "/auth/register", json={"email": existing_zero_email, "password": PASSWORD}
    ).json()["access_token"]
    later_invite = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": existing_zero_email, "role": "viewer"},
        headers=owner_headers,
    )
    assert later_invite.status_code == 201
    later_accept = client.post(
        "/organizations/invitations/accept",
        json={"token": later_invite.json()["token"]},
        headers=auth_headers(existing_zero_token),
    )
    assert later_accept.status_code == 200
    assert later_accept.json() == {"organization_id": org_id, "role": "viewer"}
    assert client.get("/auth/me", headers=auth_headers(existing_zero_token)).json()[
        "organizations"
    ] == [{"id": org_id, "name": "Hiring Team Org", "role": "viewer", "status": "active"}]


# ---------------------------------------------------------------------------
# E. Existing user & organization data preservation test
# ---------------------------------------------------------------------------


def test_new_registrations_preserve_existing_users_organizations_and_memberships():
    existing_email = unique_email("t5_preserved_existing")
    db = SessionLocal()
    try:
        existing_user = User(
            email=existing_email,
            hashed_password=hash_password(PASSWORD),
            full_name="Preserved User",
            is_active=True,
            is_platform_admin=False,
        )
        db.add(existing_user)
        db.flush()
        existing_org = Organization(name="Preserved Workspace", created_by=existing_user.id)
        db.add(existing_org)
        db.flush()
        existing_membership = OrganizationMembership(
            organization_id=existing_org.id,
            user_id=existing_user.id,
            role="owner",
        )
        db.add(existing_membership)
        db.commit()
        existing_user_id = existing_user.id
        existing_org_id = existing_org.id
        existing_membership_id = existing_membership.id
    finally:
        db.close()

    # Register several new public users
    for idx in range(3):
        resp = client.post(
            "/auth/register",
            json={"email": unique_email(f"t5_new_{idx}"), "password": PASSWORD},
        )
        assert resp.status_code == 200

    # Verify existing user, organization, and membership are completely untouched
    db = SessionLocal()
    try:
        user_after = db.get(User, existing_user_id)
        org_after = db.get(Organization, existing_org_id)
        membership_after = db.get(OrganizationMembership, existing_membership_id)
        assert user_after is not None
        assert user_after.is_active is True
        assert user_after.is_platform_admin is False
        assert org_after is not None and org_after.name == "Preserved Workspace"
        assert membership_after is not None and membership_after.role == "owner"
    finally:
        db.close()

    login_token = client.post(
        "/auth/login", json={"email": existing_email, "password": PASSWORD}
    ).json()["access_token"]
    me = client.get("/auth/me", headers=auth_headers(login_token)).json()
    assert me["organizations"] == [
        {"id": existing_org_id, "name": "Preserved Workspace", "role": "owner", "status": "active"}
    ]
    assert client.get("/jobs/", headers=auth_headers(login_token, existing_org_id)).status_code == 200
