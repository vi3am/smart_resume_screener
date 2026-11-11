from datetime import datetime, timedelta, timezone
import uuid

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.models.models import OrganizationInvitation
from main import app


client = TestClient(app)
PASSWORD = "Test-Pass-123!"


def register(email: str) -> dict[str, str]:
    response = client.post(
        "/auth/register",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    organizations = client.get(
        "/organizations/",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert organizations.status_code == 200, organizations.text
    organization_id = organizations.json()[0]["id"]
    return {
        "Authorization": f"Bearer {token}",
        "X-Organization-ID": str(organization_id),
    }


def unique_email(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}@example.com"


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

    invitee_headers = register(email)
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
    ).status_code == 404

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
