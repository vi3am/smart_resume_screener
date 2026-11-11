import uuid

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.models.models import Resume, ScoringResult, ScoringRun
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
    return {
        "Authorization": f"Bearer {token}",
        "X-Organization-ID": str(organizations.json()[0]["id"]),
    }


def create_job(headers: dict[str, str]) -> dict:
    response = client.post(
        "/jobs/",
        json={
            "title": "Synthetic Data Engineer",
            "description": "A synthetic role for archive API tests.",
            "required_skills": ["Python"],
            "min_years_experience": 2,
            "min_education_level": "bachelor",
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()


def invite_member(owner_headers: dict[str, str], email: str, role: str) -> dict[str, str]:
    organization_id = owner_headers["X-Organization-ID"]
    invitation = client.post(
        f"/organizations/{organization_id}/invitations",
        json={"email": email, "role": role},
        headers=owner_headers,
    )
    assert invitation.status_code == 201, invitation.text

    member_headers = register(email)
    accepted = client.post(
        "/organizations/invitations/accept",
        json={"token": invitation.json()["token"]},
        headers=member_headers,
    )
    assert accepted.status_code == 200, accepted.text
    member_headers["X-Organization-ID"] = organization_id
    return member_headers


def test_archive_default_listing_authorization_and_role_restrictions():
    owner = register(f"archive_owner_{uuid.uuid4().hex}@example.com")
    job = create_job(owner)
    assert job["is_archived"] is False

    listed = client.get("/jobs/", headers=owner)
    assert listed.status_code == 200, listed.text
    listed_job = next(item for item in listed.json() if item["id"] == job["id"])
    assert listed_job["is_archived"] is False

    assert client.patch(
        f"/jobs/{job['id']}/archive",
        json={"is_archived": True},
    ).status_code == 401
    assert client.patch(
        "/jobs/99999999/archive",
        json={"is_archived": True},
        headers=owner,
    ).status_code == 404

    outsider = register(f"archive_outsider_{uuid.uuid4().hex}@example.com")
    assert client.get(f"/jobs/{job['id']}", headers=outsider).status_code == 404
    assert client.patch(
        f"/jobs/{job['id']}/archive",
        json={"is_archived": True},
        headers=outsider,
    ).status_code == 404

    viewer = invite_member(
        owner,
        f"archive_viewer_{uuid.uuid4().hex}@example.com",
        "viewer",
    )
    denied = client.patch(
        f"/jobs/{job['id']}/archive",
        json={"is_archived": True},
        headers=viewer,
    )
    assert denied.status_code == 403

    archived = client.patch(
        f"/jobs/{job['id']}/archive",
        json={"is_archived": True},
        headers=owner,
    )
    assert archived.status_code == 200, archived.text
    assert archived.json()["is_archived"] is True

    archived_list = client.get("/jobs/", headers=owner)
    archived_job = next(item for item in archived_list.json() if item["id"] == job["id"])
    assert archived_job["is_archived"] is True

    recruiter = invite_member(
        owner,
        f"archive_recruiter_{uuid.uuid4().hex}@example.com",
        "recruiter",
    )
    restored = client.patch(
        f"/jobs/{job['id']}/archive",
        json={"is_archived": False},
        headers=recruiter,
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["is_archived"] is False


def test_archiving_preserves_resume_and_current_scoring_results():
    owner = register(f"archive_data_owner_{uuid.uuid4().hex}@example.com")
    job = create_job(owner)
    with SessionLocal() as db:
        resume = Resume(
            job_id=job["id"],
            filename="synthetic_candidate.pdf",
            raw_text="Synthetic candidate with Python experience.",
            parsed_data="{}",
            status="done",
        )
        db.add(resume)
        db.flush()
        scoring_run = ScoringRun(
            job_id=job["id"],
            method="hybrid_v2",
            weights={"skills": 40, "experience": 20, "education": 10, "semantic": 30},
            resume_count=1,
        )
        db.add(scoring_run)
        db.flush()
        scoring_result = ScoringResult(
            scoring_run_id=scoring_run.id,
            resume_id=resume.id,
            skills_score=100,
            experience_score=50,
            education_score=100,
            semantic_score=75,
            overall_score=80,
            matched_skills=["Python"],
            missing_skills=[],
        )
        db.add(scoring_result)
        db.commit()
        resume_id = resume.id
        scoring_run_id = scoring_run.id

    latest_before = client.get(f"/jobs/{job['id']}/scoring-runs/latest", headers=owner)
    assert latest_before.status_code == 200, latest_before.text
    assert latest_before.json()["id"] == scoring_run_id

    archived = client.patch(
        f"/jobs/{job['id']}/archive",
        json={"is_archived": True},
        headers=owner,
    )
    assert archived.status_code == 200, archived.text
    assert archived.json()["is_archived"] is True

    resumes = client.get(f"/jobs/{job['id']}/resumes/", headers=owner)
    assert resumes.status_code == 200, resumes.text
    assert any(item["id"] == resume_id for item in resumes.json())

    latest_after = client.get(f"/jobs/{job['id']}/scoring-runs/latest", headers=owner)
    assert latest_after.status_code == 200, latest_after.text
    assert latest_after.json()["id"] == scoring_run_id

    with SessionLocal() as db:
        assert db.query(Resume).filter(Resume.id == resume_id).count() == 1
        assert db.query(ScoringResult).filter(
            ScoringResult.scoring_run_id == scoring_run_id,
            ScoringResult.resume_id == resume_id,
        ).count() == 1
