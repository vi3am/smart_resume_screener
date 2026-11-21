from datetime import datetime, timedelta, timezone
import uuid

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.models.models import OrganizationInvitation
from main import app
from tests.org_helpers import provision_owner_organization, unique_email


client = TestClient(app)
PASSWORD = "Test-Pass-123!"


def register(email: str) -> dict[str, str]:
    response = client.post(
        "/auth/register",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    organization_id = provision_owner_organization(email)
    return {
        "Authorization": f"Bearer {token}",
        "X-Organization-ID": str(organization_id),
    }


def register_account(email: str) -> dict[str, str]:
    response = client.post(
        "/auth/register",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def create_job(headers: dict[str, str], title: str = "Data Engineer") -> dict:
    response = client.post(
        "/jobs/",
        json={
            "title": title,
            "description": "Build and maintain data pipelines.",
            "required_skills": ["python", "sql"],
            "min_years_experience": 2,
            "min_education_level": "bachelor",
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()


def invite_and_accept(
    owner_headers: dict[str, str],
    email: str,
    role: str,
) -> dict[str, str]:
    organization_id = owner_headers["X-Organization-ID"]
    created = client.post(
        f"/organizations/{organization_id}/invitations",
        json={"email": email, "role": role},
        headers=owner_headers,
    )
    assert created.status_code == 201, created.text

    invitee_headers = register_account(email)
    accepted = client.post(
        "/organizations/invitations/accept",
        json={"token": created.json()["token"]},
        headers=invitee_headers,
    )
    assert accepted.status_code == 200, accepted.text
    invitee_headers["X-Organization-ID"] = organization_id
    return invitee_headers


def test_viewer_can_read_but_cannot_change_candidate_or_job_data():
    owner = register(unique_email("org_owner"))
    job = create_job(owner)
    viewer = invite_and_accept(owner, unique_email("org_viewer"), "viewer")

    assert client.get(f"/jobs/{job['id']}", headers=viewer).status_code == 200
    assert client.get(f"/jobs/{job['id']}/resumes/", headers=viewer).status_code == 200
    assert client.get("/organizations/", headers=viewer).status_code == 200
    organization_id = viewer["X-Organization-ID"]
    assert client.get(
        f"/organizations/{organization_id}/invitations",
        headers=viewer,
    ).status_code == 403
    member_id = client.get(
        f"/organizations/{organization_id}/members",
        headers=viewer,
    ).json()[0]["id"]
    assert client.delete(
        f"/organizations/{organization_id}/members/{member_id}",
        headers=viewer,
    ).status_code == 403

    update = client.put(
        f"/jobs/{job['id']}",
        json={
            "title": "Changed title",
            "description": "Changed description.",
            "required_skills": [],
            "min_years_experience": 0,
            "min_education_level": "high_school",
        },
        headers=viewer,
    )
    assert update.status_code == 403
    assert client.delete(f"/jobs/{job['id']}", headers=viewer).status_code == 403
    assert client.delete(f"/jobs/{job['id']}/resumes/999999", headers=viewer).status_code == 403
    assert client.post(
        f"/jobs/{job['id']}/resumes/",
        headers=viewer,
        files={"file": ("resume.pdf", b"%PDF-1.4", "application/pdf")},
    ).status_code == 403
    assert client.post(
        f"/jobs/{job['id']}/scoring-runs/",
        headers=viewer,
    ).status_code == 403


def test_recruiter_can_manage_pipeline_but_cannot_delete_jobs():
    owner = register(unique_email("role_owner"))
    recruiter = invite_and_accept(owner, unique_email("org_recruiter"), "recruiter")
    job = create_job(recruiter, title="Recruiter-created role")

    updated = client.put(
        f"/jobs/{job['id']}",
        json={
            "title": "Updated role",
            "description": "Updated job description.",
            "required_skills": ["python"],
            "min_years_experience": 1,
            "min_education_level": "associate",
        },
        headers=recruiter,
    )
    assert updated.status_code == 200, updated.text
    assert client.delete(f"/jobs/{job['id']}", headers=recruiter).status_code == 403


def test_admin_can_manage_members_but_cannot_grant_admin_role():
    owner = register(unique_email("admin_owner"))
    admin = invite_and_accept(owner, unique_email("org_admin"), "admin")
    organization_id = owner["X-Organization-ID"]

    denied = client.post(
        f"/organizations/{organization_id}/invitations",
        json={"email": unique_email("second_admin"), "role": "admin"},
        headers=admin,
    )
    assert denied.status_code == 403

    invited = client.post(
        f"/organizations/{organization_id}/invitations",
        json={"email": unique_email("admin_recruiter"), "role": "recruiter"},
        headers=admin,
    )
    assert invited.status_code == 201, invited.text
    second_admin_email = unique_email("second_org_admin")
    second_admin = invite_and_accept(owner, second_admin_email, "admin")
    assert second_admin["X-Organization-ID"] == organization_id
    second_admin_member = next(
        member
        for member in client.get(
            f"/organizations/{organization_id}/members",
            headers=owner,
        ).json()
        if member["email"] == second_admin_email
    )
    denied_role_change = client.patch(
        f"/organizations/{organization_id}/members/{second_admin_member['id']}",
        params={"role": "recruiter"},
        headers=admin,
    )
    assert denied_role_change.status_code == 403
    owner_role_change = client.patch(
        f"/organizations/{organization_id}/members/{second_admin_member['id']}",
        params={"role": "viewer"},
        headers=owner,
    )
    assert owner_role_change.status_code == 200
    assert owner_role_change.json()["role"] == "viewer"
    assert client.delete(
        f"/organizations/{organization_id}/members/{second_admin_member['id']}",
        headers=owner,
    ).status_code == 200
    assert client.get(f"/jobs/", headers=admin).status_code == 200
    admin_job = create_job(admin, title="Admin-created role")
    assert client.delete(f"/jobs/{admin_job['id']}", headers=admin).status_code == 200


def test_membership_isolation_and_invitation_email_and_replay_checks():
    owner = register(unique_email("isolated_owner"))
    job = create_job(owner)
    other_user = register(unique_email("isolated_other"))
    other_organization = other_user["X-Organization-ID"]

    hidden_job = client.get(
        f"/jobs/{job['id']}",
        headers={**other_user, "X-Organization-ID": other_organization},
    )
    assert hidden_job.status_code == 404
    assert client.get(
        f"/organizations/{owner['X-Organization-ID']}/members",
        headers=other_user,
    ).status_code == 400
    assert client.get(
        f"/organizations/{owner['X-Organization-ID']}/members",
        headers={"Authorization": other_user["Authorization"]},
    ).status_code == 403

    invite = client.post(
        f"/organizations/{owner['X-Organization-ID']}/invitations",
        json={"email": unique_email("invite_target"), "role": "viewer"},
        headers=owner,
    )
    assert invite.status_code == 201, invite.text
    token = invite.json()["token"]

    wrong_user = register(unique_email("wrong_invitee"))
    wrong_accept = client.post(
        "/organizations/invitations/accept",
        json={"token": token},
        headers=wrong_user,
    )
    assert wrong_accept.status_code == 403

    target_headers = register(invite.json()["email"])
    accepted = client.post(
        "/organizations/invitations/accept",
        json={"token": token},
        headers=target_headers,
    )
    assert accepted.status_code == 200, accepted.text
    replay = client.post(
        "/organizations/invitations/accept",
        json={"token": token},
        headers=target_headers,
    )
    assert replay.status_code == 400

    expired_invite = client.post(
        f"/organizations/{owner['X-Organization-ID']}/invitations",
        json={"email": unique_email("expired_invitee"), "role": "viewer"},
        headers=owner,
    )
    assert expired_invite.status_code == 201, expired_invite.text
    db = SessionLocal()
    try:
        invitation = db.get(OrganizationInvitation, expired_invite.json()["id"])
        invitation.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
        db.commit()
    finally:
        db.close()
    expired_user = register(expired_invite.json()["email"])
    expired_accept = client.post(
        "/organizations/invitations/accept",
        json={"token": expired_invite.json()["token"]},
        headers=expired_user,
    )
    assert expired_accept.status_code == 400


def test_invitation_member_lookup_treats_like_wildcards_literally():
    owner = register(unique_email("wildcard_owner"))
    organization_id = owner["X-Organization-ID"]
    tag = uuid.uuid4().hex
    # "_" and "%" are LIKE wildcards; existing members must not match unrelated invitees.
    invite_and_accept(owner, f"wildx{tag}@example.com", "viewer")
    invite_and_accept(owner, f"wildxy{tag}@example.com", "viewer")

    for unrelated in (f"wild_{tag}@example.com", f"wild%{tag}@example.com"):
        invited = client.post(
            f"/organizations/{organization_id}/invitations",
            json={"email": unrelated, "role": "viewer"},
            headers=owner,
        )
        assert invited.status_code == 201, invited.text

    # Mixed-case spelling of a real member is still an exact (case-insensitive) match.
    duplicate_member = client.post(
        f"/organizations/{organization_id}/invitations",
        json={"email": f"WildX{tag}@Example.COM", "role": "viewer"},
        headers=owner,
    )
    assert duplicate_member.status_code == 409


def test_percent_sign_member_is_matched_exactly_and_mixed_case_invite_is_accepted():
    owner = register(unique_email("percent_owner"))
    organization_id = owner["X-Organization-ID"]
    tag = uuid.uuid4().hex
    member_email = f"pct%{tag}@example.com"
    invite_and_accept(owner, member_email, "recruiter")

    # An address that a "%" wildcard would match must not conflict with the member.
    other = client.post(
        f"/organizations/{organization_id}/invitations",
        json={"email": f"pctZZ{tag}@example.com", "role": "viewer"},
        headers=owner,
    )
    assert other.status_code == 201, other.text
    again = client.post(
        f"/organizations/{organization_id}/invitations",
        json={"email": member_email.upper(), "role": "viewer"},
        headers=owner,
    )
    assert again.status_code == 409

    # Invitation stored under normalized email can be accepted by the mixed-case spelling.
    mixed = f"Mixed.{tag}@Example.com"
    created = client.post(
        f"/organizations/{organization_id}/invitations",
        json={"email": mixed, "role": "viewer"},
        headers=owner,
    )
    assert created.status_code == 201, created.text
    assert created.json()["email"] == mixed.lower()
    invitee = register(mixed)
    accepted = client.post(
        "/organizations/invitations/accept",
        json={"token": created.json()["token"]},
        headers=invitee,
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["role"] == "viewer"


def test_admin_cannot_revoke_admin_invitations():
    owner = register(unique_email("revoke_owner"))
    admin = invite_and_accept(owner, unique_email("revoke_admin"), "admin")
    organization_id = owner["X-Organization-ID"]

    admin_invite = client.post(
        f"/organizations/{organization_id}/invitations",
        json={"email": unique_email("pending_admin"), "role": "admin"},
        headers=owner,
    )
    assert admin_invite.status_code == 201, admin_invite.text
    recruiter_invite = client.post(
        f"/organizations/{organization_id}/invitations",
        json={"email": unique_email("pending_recruiter"), "role": "recruiter"},
        headers=admin,
    )
    assert recruiter_invite.status_code == 201, recruiter_invite.text

    denied = client.delete(
        f"/organizations/{organization_id}/invitations/{admin_invite.json()['id']}",
        headers=admin,
    )
    assert denied.status_code == 403
    assert client.delete(
        f"/organizations/{organization_id}/invitations/{recruiter_invite.json()['id']}",
        headers=admin,
    ).status_code == 200
    assert client.delete(
        f"/organizations/{organization_id}/invitations/{admin_invite.json()['id']}",
        headers=owner,
    ).status_code == 200


def test_organization_payloads_reject_unknown_fields():
    from app.core.security import create_access_token, hash_password
    from app.models.models import User

    owner = register(unique_email("strict_owner"))
    organization_id = owner["X-Organization-ID"]

    platform_admin_email = unique_email("strict_platform_admin")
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
    platform_admin_headers = {
        "Authorization": f"Bearer {create_access_token({'sub': platform_admin_email})}"
    }

    assert client.post(
        "/organizations/",
        json={"name": "Strict Org", "role": "owner"},
        headers=platform_admin_headers,
    ).status_code == 422
    assert client.post(
        f"/organizations/{organization_id}/invitations",
        json={"email": unique_email("strict_invitee"), "role": "viewer", "organization_id": 1},
        headers=owner,
    ).status_code == 422

    invite = client.post(
        f"/organizations/{organization_id}/invitations",
        json={"email": unique_email("strict_accept"), "role": "viewer"},
        headers=owner,
    )
    assert invite.status_code == 201, invite.text
    invitee = register(invite.json()["email"])
    role_choice = client.post(
        "/organizations/invitations/accept",
        json={"token": invite.json()["token"], "role": "admin"},
        headers=invitee,
    )
    assert role_choice.status_code == 422


def test_invitation_expiry_uses_configured_days(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "INVITE_DAYS", 2)
    owner = register(unique_email("expiry_owner"))
    before = datetime.now(timezone.utc)
    invite = client.post(
        f"/organizations/{owner['X-Organization-ID']}/invitations",
        json={"email": unique_email("expiry_invitee"), "role": "viewer"},
        headers=owner,
    )
    after = datetime.now(timezone.utc)
    assert invite.status_code == 201, invite.text
    expires_at = datetime.fromisoformat(invite.json()["expires_at"])
    assert before + timedelta(days=2) <= expires_at <= after + timedelta(days=2)


def test_recruiter_and_viewer_cannot_revoke_or_list_invitations():
    owner = register(unique_email("rv_owner"))
    recruiter = invite_and_accept(owner, unique_email("rv_recruiter"), "recruiter")
    viewer = invite_and_accept(owner, unique_email("rv_viewer"), "viewer")
    organization_id = owner["X-Organization-ID"]
    invite = client.post(
        f"/organizations/{organization_id}/invitations",
        json={"email": unique_email("rv_pending"), "role": "viewer"},
        headers=owner,
    )
    assert invite.status_code == 201, invite.text
    url = f"/organizations/{organization_id}/invitations/{invite.json()['id']}"

    for headers in (recruiter, viewer):
        assert client.delete(url, headers=headers).status_code == 403
        assert client.get(
            f"/organizations/{organization_id}/invitations", headers=headers
        ).status_code == 403
        assert client.post(
            f"/organizations/{organization_id}/invitations",
            json={"email": unique_email("rv_new"), "role": "viewer"},
            headers=headers,
        ).status_code == 403
    assert client.delete(url, headers=owner).status_code == 200


def test_owner_can_revoke_any_invitation_and_revoked_token_is_unusable():
    owner = register(unique_email("revoke_any_owner"))
    organization_id = owner["X-Organization-ID"]
    for role in ("admin", "recruiter", "viewer"):
        invite = client.post(
            f"/organizations/{organization_id}/invitations",
            json={"email": unique_email(f"revoke_{role}"), "role": role},
            headers=owner,
        )
        assert invite.status_code == 201, invite.text
        assert client.delete(
            f"/organizations/{organization_id}/invitations/{invite.json()['id']}",
            headers=owner,
        ).status_code == 200
        invitee = register(invite.json()["email"])
        assert client.post(
            "/organizations/invitations/accept",
            json={"token": invite.json()["token"]},
            headers=invitee,
        ).status_code == 400


def test_invite_days_setting_must_be_positive_and_defaults_to_seven():
    import pytest
    from pydantic import ValidationError
    from app.config import Settings

    assert Settings.model_fields["INVITE_DAYS"].default == 7
    for bad in (0, -1):
        with pytest.raises(ValidationError):
            Settings(INVITE_DAYS=bad)
    assert Settings(INVITE_DAYS=3).INVITE_DAYS == 3
