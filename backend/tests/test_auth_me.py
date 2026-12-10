from fastapi.testclient import TestClient

from app.core.security import create_access_token, hash_password
from app.database import SessionLocal
from app.models.models import Organization, OrganizationMembership, User
from main import app
from tests.org_helpers import provision_owner_organization, unique_email


client = TestClient(app)
PASSWORD = "AuthMe-Test-Password-123!"


def register_user(email: str, full_name: str | None = None) -> tuple[str, str]:
    payload: dict[str, str] = {"email": email, "password": PASSWORD}
    if full_name is not None:
        payload["full_name"] = full_name
    response = client.post("/auth/register", json=payload)
    assert response.status_code == 200, response.text
    refresh_cookie = response.cookies.get("refresh_token") or ""
    return response.json()["access_token"], refresh_cookie


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_auth_me_requires_authentication():
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer invalid-token"}).status_code == 401

    email = unique_email("me_refresh_only")
    _, refresh_cookie = register_user(email)
    assert refresh_cookie
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {refresh_cookie}"}).status_code == 401


def test_auth_me_returns_authenticated_profile_and_single_organization():
    email = unique_email("me_single")
    token, refresh_cookie = register_user(email, full_name="Alice Recruiter")
    provision_owner_organization(email, name="Alice's Workspace")

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).one()
        membership = (
            db.query(OrganizationMembership)
            .filter(OrganizationMembership.user_id == user.id)
            .one()
        )
        org = db.query(Organization).filter(Organization.id == membership.organization_id).one()
        expected_user_id = user.id
        expected_org_id = org.id
        expected_org_name = org.name
        expected_hash = user.hashed_password
    finally:
        db.close()

    response = client.get("/auth/me", headers=auth_headers(token))
    assert response.status_code == 200, response.text
    body = response.json()

    assert set(body.keys()) == {
        "id",
        "email",
        "full_name",
        "is_active",
        "is_platform_admin",
        "organizations",
    }
    assert body == {
        "id": expected_user_id,
        "email": email,
        "full_name": "Alice Recruiter",
        "is_active": True,
        "is_platform_admin": False,
        "organizations": [
            {
                "id": expected_org_id,
                "name": expected_org_name,
                "role": "owner",
                "status": "active",
            }
        ],
    }

    # Sensitive authentication fields and legacy user.role must never be exposed.
    assert "hashed_password" not in body
    assert "password" not in body
    assert "role" not in body
    assert "refresh_token" not in body
    assert PASSWORD not in response.text
    assert expected_hash not in response.text
    assert refresh_cookie not in response.text


def test_auth_me_returns_multiple_organizations_with_distinct_roles():
    member_email = unique_email("me_multi")
    member_token, _ = register_user(member_email, full_name="Multi Org Member")
    provision_owner_organization(member_email, name="Member Owner Org")

    platform_admin_email = unique_email("me_platform_admin")
    db = SessionLocal()
    try:
        db.add(
            User(
                email=platform_admin_email,
                hashed_password=hash_password(PASSWORD),
                is_active=True,
                is_platform_admin=True,
            )
        )
        db.commit()
    finally:
        db.close()
    platform_admin_token = create_access_token({"sub": platform_admin_email})

    org_a_owner_email = unique_email("me_org_a_owner")
    org_b_owner_email = unique_email("me_org_b_owner")
    org_c_owner_email = unique_email("me_org_c_owner")
    org_a_owner_token, _ = register_user(org_a_owner_email)
    org_b_owner_token, _ = register_user(org_b_owner_email)
    org_c_owner_token, _ = register_user(org_c_owner_email)

    def create_org_and_invite(
        owner_email: str,
        owner_token: str,
        org_name: str,
        role: str,
    ) -> tuple[int, str]:
        created_org = client.post(
            "/organizations/",
            json={"name": org_name, "owner_email": owner_email},
            headers=auth_headers(platform_admin_token),
        )
        assert created_org.status_code == 201, created_org.text
        org_id = created_org.json()["id"]

        invite = client.post(
            f"/organizations/{org_id}/invitations",
            json={"email": member_email, "role": role},
            headers={**auth_headers(owner_token), "X-Organization-ID": str(org_id)},
        )
        assert invite.status_code == 201, invite.text
        invite_token = invite.json()["token"]

        accepted = client.post(
            "/organizations/invitations/accept",
            json={"token": invite_token},
            headers=auth_headers(member_token),
        )
        assert accepted.status_code == 200, accepted.text
        return org_id, invite_token

    org_a_id, invite_token_a = create_org_and_invite(
        org_a_owner_email, org_a_owner_token, "ABC Technology", "recruiter"
    )
    org_b_id, invite_token_b = create_org_and_invite(
        org_b_owner_email, org_b_owner_token, "XYZ Company", "viewer"
    )
    org_c_id, invite_token_c = create_org_and_invite(
        org_c_owner_email, org_c_owner_token, "Admin Corp", "admin"
    )

    response = client.get("/auth/me", headers=auth_headers(member_token))
    assert response.status_code == 200, response.text
    body = response.json()

    orgs_by_id = {org["id"]: org for org in body["organizations"]}
    assert len(body["organizations"]) == 4
    assert orgs_by_id[org_a_id] == {"id": org_a_id, "name": "ABC Technology", "role": "recruiter", "status": "active"}
    assert orgs_by_id[org_b_id] == {"id": org_b_id, "name": "XYZ Company", "role": "viewer", "status": "active"}
    assert orgs_by_id[org_c_id] == {"id": org_c_id, "name": "Admin Corp", "role": "admin", "status": "active"}

    roles = {org["role"] for org in body["organizations"]}
    assert roles == {"owner", "admin", "recruiter", "viewer"}

    for secret_token in (invite_token_a, invite_token_b, invite_token_c):
        assert secret_token not in response.text


def test_auth_me_returns_empty_organizations_when_user_has_no_memberships():
    email = unique_email("me_no_org")
    db = SessionLocal()
    try:
        user = User(
            email=email,
            hashed_password=hash_password(PASSWORD),
            full_name="No Org User",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        expected_user_id = user.id
    finally:
        db.close()

    token = create_access_token({"sub": email})
    response = client.get("/auth/me", headers=auth_headers(token))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body == {
        "id": expected_user_id,
        "email": email,
        "full_name": "No Org User",
        "is_active": True,
        "is_platform_admin": False,
        "organizations": [],
    }
    assert isinstance(body["organizations"], list)


def test_auth_me_cannot_access_another_users_profile_via_parameters_or_headers():
    alice_email = unique_email("me_alice")
    bob_email = unique_email("me_bob")
    alice_token, _ = register_user(alice_email, full_name="Alice")
    bob_token, _ = register_user(bob_email, full_name="Bob")
    provision_owner_organization(alice_email, name="Alice Org")
    provision_owner_organization(bob_email, name="Bob Org")

    alice_profile = client.get("/auth/me", headers=auth_headers(alice_token)).json()
    bob_profile = client.get("/auth/me", headers=auth_headers(bob_token)).json()
    assert alice_profile["id"] != bob_profile["id"]
    bob_org_id = bob_profile["organizations"][0]["id"]

    tampered = client.get(
        "/auth/me",
        params={
            "user_id": bob_profile["id"],
            "id": bob_profile["id"],
            "email": bob_email,
            "organization_id": bob_org_id,
        },
        headers={
            **auth_headers(alice_token),
            "X-Organization-ID": str(bob_org_id),
        },
    )
    assert tampered.status_code == 200, tampered.text
    assert tampered.json() == alice_profile
    assert all(org["id"] != bob_org_id for org in tampered.json()["organizations"])
