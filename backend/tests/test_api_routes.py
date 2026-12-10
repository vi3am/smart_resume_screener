import uuid
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.routers import resumes as resume_routes
from app.services import parser
from app.services import resume_uploads
from app.services.resume_processing import process_resume
from app.services import scoring_runs as scoring_runs_service
from main import app
from tests.org_helpers import add_member, provision_owner_organization, register_org_owner, unique_email

client = TestClient(app)


def register_user(email: str, password: str = "Test-Pass-123!"):
    response = client.post(
        "/auth/register",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.text
    org_id = provision_owner_organization(email)
    return response.json()["access_token"], org_id


def auth_headers(email: str, password: str = "Test-Pass-123!"):
    token, org_id = register_user(email, password=password)
    return {"Authorization": f"Bearer {token}", "X-Organization-ID": str(org_id)}


def create_job(headers, title: str = "Data Engineer", description: str = "Build and maintain ETL pipelines."):
    response = client.post(
        "/jobs/",
        json={
            "title": title,
            "description": description,
            "required_skills": ["python", "sql"],
            "min_years_experience": 3,
            "min_education_level": "bachelor",
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_job_routes_crud_and_access_control():
    owner_email = f"jobs_owner_{uuid.uuid4().hex}@example.com"
    other_email = f"jobs_other_{uuid.uuid4().hex}@example.com"
    owner_headers = auth_headers(owner_email)
    other_headers = auth_headers(other_email)

    job = create_job(owner_headers, title="Senior Data Engineer")
    assert job["title"] == "Senior Data Engineer"
    assert job["required_skills"] == ["python", "sql"]

    list_response = client.get("/jobs/", headers=owner_headers)
    assert list_response.status_code == 200, list_response.text
    assert any(item["id"] == job["id"] for item in list_response.json())

    forbidden = client.get(f"/jobs/{job['id']}", headers=other_headers)
    assert forbidden.status_code == 404, forbidden.text

    updated = client.put(
        f"/jobs/{job['id']}",
        json={
            "title": "Lead Data Engineer",
            "description": "Lead ETL and analytics projects across the company.",
            "required_skills": ["python", "sql", "dbt"],
            "min_years_experience": 5,
            "min_education_level": "master",
        },
        headers=owner_headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["title"] == "Lead Data Engineer"
    assert updated.json()["required_skills"] == ["python", "sql", "dbt"]

    archived = client.patch(
        f"/jobs/{job['id']}/archive",
        json={"is_archived": True},
        headers=owner_headers,
    )
    assert archived.status_code == 200, archived.text
    assert archived.json()["is_archived"] is True

    forbidden_archive = client.patch(
        f"/jobs/{job['id']}/archive",
        json={"is_archived": False},
        headers=other_headers,
    )
    assert forbidden_archive.status_code == 404, forbidden_archive.text

    restored = client.patch(
        f"/jobs/{job['id']}/archive",
        json={"is_archived": False},
        headers=owner_headers,
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["is_archived"] is False

    deleted = client.delete(f"/jobs/{job['id']}", headers=owner_headers)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json() == {"deleted": True}

    missing = client.get(f"/jobs/{job['id']}", headers=owner_headers)
    assert missing.status_code == 404, missing.text


def test_job_title_and_description_cannot_be_blank():
    headers = auth_headers(f"jobs_blank_{uuid.uuid4().hex}@example.com")
    for payload in (
        {"title": "   ", "description": "A useful description"},
        {"title": "A useful title", "description": "   "},
    ):
        response = client.post("/jobs/", json=payload, headers=headers)
        assert response.status_code == 422


def test_job_extract_skills_endpoint_and_rbac():
    _, _, org_id, owner_headers = register_org_owner(unique_email("job_extract_owner"))
    _, _, _, viewer_headers = add_member(org_id, unique_email("job_extract_viewer"), "viewer")

    extracted = client.post(
        "/jobs/extract-skills",
        json={
            "title": "Senior Backend Engineer (Python)",
            "description": "Build REST API services using FastAPI, PostgreSQL, and Docker.",
        },
        headers=owner_headers,
    )
    assert extracted.status_code == 200, extracted.text
    assert extracted.json()["skills"] == ["Python", "REST API", "PostgreSQL", "Docker", "FastAPI"]

    empty = client.post(
        "/jobs/extract-skills",
        json={"title": "   ", "description": ""},
        headers=owner_headers,
    )
    assert empty.status_code == 200
    assert empty.json() == {"skills": []}

    forbidden = client.post(
        "/jobs/extract-skills",
        json={"title": "Backend", "description": "Python and SQL"},
        headers=viewer_headers,
    )
    assert forbidden.status_code == 403

    unauthenticated = client.post(
        "/jobs/extract-skills",
        json={"title": "Backend", "description": "Python and SQL"},
    )
    assert unauthenticated.status_code == 401


def test_resume_routes_upload_reparse_and_ranking(monkeypatch):
    owner_email = f"resumes_owner_{uuid.uuid4().hex}@example.com"
    other_email = f"resumes_other_{uuid.uuid4().hex}@example.com"
    owner_headers = auth_headers(owner_email)
    other_headers = auth_headers(other_email)
    job = create_job(owner_headers, title="Python Engineer")

    queued_ids = []
    monkeypatch.setattr(resume_uploads, "enqueue_resume_item", queued_ids.append)
    monkeypatch.setattr(resume_uploads, "reserve_resume_uploads", lambda *_: True)
    monkeypatch.setattr(parser, "extract_text", lambda _: "Alice Example has 4 years of Python and SQL experience")
    monkeypatch.setattr(parser, "parse_resume", lambda _: {"name": "Alice Example", "years_experience": 4})
    monkeypatch.setattr(resume_routes, "score_resumes_batch", lambda _jd, texts: [0.92 for _ in texts])

    upload = client.post(
        f"/jobs/{job['id']}/resumes/",
        headers=owner_headers,
        files={"file": ("alice.pdf", b"%PDF-1.4\nAlice Example", "application/pdf")},
    )
    assert upload.status_code == 202, upload.text
    uploaded = upload.json()
    assert uploaded["filename"] == "alice.pdf"
    assert uploaded["status"] == "queued"
    assert uploaded["batch_id"]
    resume_id = uploaded["id"]
    process_resume(queued_ids[0])

    listing = client.get(f"/jobs/{job['id']}/resumes/", headers=owner_headers)
    assert listing.status_code == 200, listing.text
    assert any(item["id"] == resume_id for item in listing.json())

    resume_text = client.get(
        f"/jobs/{job['id']}/resumes/{resume_id}/text",
        headers=owner_headers,
    )
    assert resume_text.status_code == 200, resume_text.text
    assert "Alice Example has 4 years" in resume_text.json()["text"]

    denied = client.post(
        f"/jobs/{job['id']}/resumes/",
        headers=other_headers,
        files={"file": ("blocked.pdf", b"%PDF-1.4\nBlocked", "application/pdf")},
    )
    assert denied.status_code == 404, denied.text

    forbidden_skills_update = client.put(
        f"/jobs/{job['id']}/resumes/{resume_id}/skills",
        headers=other_headers,
        json={"skills": ["Python"]},
    )
    assert forbidden_skills_update.status_code == 404
    skills_update = client.put(
        f"/jobs/{job['id']}/resumes/{resume_id}/skills",
        headers=owner_headers,
        json={"skills": [" js ", "JavaScript", "Kotlin"]},
    )
    assert skills_update.status_code == 200, skills_update.text
    assert skills_update.json()["parsed_data"]["skills"] == ["JavaScript", "Kotlin"]
    assert skills_update.json()["parsed_data"]["skills_reviewed"] is True

    monkeypatch.setattr(resume_routes, "parse_resume", lambda _: {"name": "Alice Updated", "years_experience": 6})
    reparsed = client.post(f"/jobs/{job['id']}/resumes/{resume_id}/reparse", headers=owner_headers)
    assert reparsed.status_code == 200, reparsed.text
    assert reparsed.json()["status"] == "done"
    assert reparsed.json()["parsed_data"]["skills_reviewed"] is False

    rankings = client.get(f"/jobs/{job['id']}/resumes/rankings", headers=owner_headers)
    assert rankings.status_code == 200, rankings.text
    result = rankings.json()
    assert len(result) == 1
    assert result[0]["resume_id"] == resume_id
    assert result[0]["candidate_name"] == "Alice Updated"
    assert result[0]["overall_score"] == 0.92

    from app.database import SessionLocal
    from app.models.models import MatchScore

    with SessionLocal() as db:
        assert db.query(MatchScore).filter(MatchScore.resume_id == resume_id).first() is None


def test_single_resume_upload_returns_rate_limit_status(monkeypatch):
    headers = auth_headers(f"resume_rate_limit_{uuid.uuid4().hex}@example.com")
    job = create_job(headers, title="Rate Limited Role")
    monkeypatch.setattr(resume_uploads, "reserve_resume_uploads", lambda *_: False)

    response = client.post(
        f"/jobs/{job['id']}/resumes/",
        headers=headers,
        files={"file": ("rate_limited.pdf", b"%PDF-1.4\ncontent", "application/pdf")},
    )

    assert response.status_code == 429
    assert "rate limit" in response.json()["detail"].lower()


def test_scoring_routes_create_and_fetch_latest(monkeypatch):
    owner_email = f"scoring_owner_{uuid.uuid4().hex}@example.com"
    owner_headers = auth_headers(owner_email)
    job = create_job(owner_headers, title="Backend Engineer", description="Build resilient Python services with SQL and cloud APIs.")

    queued_ids = []
    monkeypatch.setattr(resume_uploads, "enqueue_resume_item", queued_ids.append)
    monkeypatch.setattr(resume_uploads, "reserve_resume_uploads", lambda *_: True)
    monkeypatch.setattr(parser, "extract_text", lambda _: "Python, SQL, docker, microservices")
    monkeypatch.setattr(parser, "parse_resume", lambda _: {"name": "Bob Candidate", "years_experience": 5})
    upload = client.post(
        f"/jobs/{job['id']}/resumes/",
        headers=owner_headers,
        files={"file": ("bob.pdf", b"%PDF-1.4\nBob Candidate", "application/pdf")},
    )
    assert upload.status_code == 202, upload.text
    second_upload = client.post(
        f"/jobs/{job['id']}/resumes/",
        headers=owner_headers,
        files={"file": ("alice.pdf", b"%PDF-1.4\nAlice Candidate", "application/pdf")},
    )
    assert second_upload.status_code == 202, second_upload.text
    for item_id in queued_ids:
        process_resume(item_id)

    def fake_score_cv(*_args, **_kwargs):
        overall = 90.0
        return SimpleNamespace(
            skills=overall,
            experience=overall,
            education=overall,
            semantic=overall,
            overall=overall,
            matched_skills=["python", "sql"],
            missing_skills=[],
        )

    monkeypatch.setattr(scoring_runs_service, "score_cv", fake_score_cv)

    created = client.post(f"/jobs/{job['id']}/scoring-runs/", headers=owner_headers)
    assert created.status_code == 201, created.text
    payload = created.json()
    assert payload["job_id"] == job["id"]
    assert payload["method"] == "hybrid_v2"
    assert len(payload["results"]) == 2
    assert [result["rank"] for result in payload["results"]] == [1, 2]
    assert [result["overall_score"] for result in payload["results"]] == [90.0, 90.0]
    assert {
        "skills_score",
        "experience_score",
        "education_score",
        "semantic_score",
        "matched_skills",
        "missing_skills",
        "experience_years",
        "required_experience_years",
        "education_level",
        "education_in_progress",
        "required_education_level",
    } <= payload["results"][0].keys()
    assert payload["results"][0]["experience_years"] == 5
    assert payload["results"][0]["required_experience_years"] == 3
    assert payload["results"][0]["required_education_level"] == "bachelor"

    latest = client.get(f"/jobs/{job['id']}/scoring-runs/latest", headers=owner_headers)
    assert latest.status_code == 200, latest.text
    assert latest.json()["id"] == payload["id"]

    repeated = client.post(f"/jobs/{job['id']}/scoring-runs/", headers=owner_headers)
    assert repeated.status_code == 201, repeated.text
    assert repeated.json()["id"] != payload["id"]
    assert repeated.json()["weights"] == payload["weights"]
    assert [
        (row["resume_id"], row["overall_score"], row["skills_score"], row["semantic_score"])
        for row in repeated.json()["results"]
    ] == [
        (row["resume_id"], row["overall_score"], row["skills_score"], row["semantic_score"])
        for row in payload["results"]
    ]

    from app.database import SessionLocal
    from app.models.models import ScoringRun

    with SessionLocal() as db:
        stored_run = db.query(ScoringRun).filter(ScoringRun.id == repeated.json()["id"]).one()
        stored_run.method = "hybrid_v1"
        db.commit()
    old_method = client.get(f"/jobs/{job['id']}/scoring-runs/latest", headers=owner_headers)
    assert old_method.status_code == 404
    assert old_method.json()["detail"] == "Scoring method changed. Run scoring again."
    with SessionLocal() as db:
        stored_run = db.query(ScoringRun).filter(ScoringRun.id == repeated.json()["id"]).one()
        stored_run.method = "hybrid_v2"
        db.commit()

    first_resume_id = payload["results"][0]["resume_id"]
    skills_update = client.put(
        f"/jobs/{job['id']}/resumes/{first_resume_id}/skills",
        headers=owner_headers,
        json={"skills": ["Python"]},
    )
    assert skills_update.status_code == 200, skills_update.text
    stale_resume_skills = client.get(
        f"/jobs/{job['id']}/scoring-runs/latest",
        headers=owner_headers,
    )
    assert stale_resume_skills.status_code == 404
    assert "Resume skills or content changed" in stale_resume_skills.json()["detail"]

    rescored = client.post(f"/jobs/{job['id']}/scoring-runs/", headers=owner_headers)
    assert rescored.status_code == 201, rescored.text
    latest_after_rescore = client.get(
        f"/jobs/{job['id']}/scoring-runs/latest",
        headers=owner_headers,
    )
    assert latest_after_rescore.status_code == 200, latest_after_rescore.text
    assert latest_after_rescore.json()["id"] == rescored.json()["id"]

    deleted_resume_id = latest_after_rescore.json()["results"][0]["resume_id"]
    deleted = client.delete(
        f"/jobs/{job['id']}/resumes/{deleted_resume_id}",
        headers=owner_headers,
    )
    assert deleted.status_code == 200, deleted.text
    stale_after_delete = client.get(
        f"/jobs/{job['id']}/scoring-runs/latest",
        headers=owner_headers,
    )
    assert stale_after_delete.status_code == 404
    assert stale_after_delete.json()["detail"] == "Resume list changed. Run scoring again."

    updated_job = client.put(
        f"/jobs/{job['id']}",
        headers=owner_headers,
        json={
            "title": "Updated Backend Engineer",
            "description": "Build resilient Python services and APIs.",
            "required_skills": ["python", "sql", "docker"],
            "min_years_experience": 5,
            "min_education_level": "bachelor",
        },
    )
    assert updated_job.status_code == 200, updated_job.text
    stale = client.get(f"/jobs/{job['id']}/scoring-runs/latest", headers=owner_headers)
    assert stale.status_code == 404
    assert stale.json()["detail"] == "Job requirements changed. Run scoring again."

    created_again = client.post(f"/jobs/{job['id']}/scoring-runs/", headers=owner_headers)
    assert created_again.status_code == 201, created_again.text
    current = client.get(f"/jobs/{job['id']}/scoring-runs/latest", headers=owner_headers)
    assert current.status_code == 200, current.text
    assert current.json()["id"] == created_again.json()["id"]


def test_reparse_rejects_unprocessed_and_marks_scoring_stale(monkeypatch):
    headers = auth_headers(f"reparse_guard_{uuid.uuid4().hex}@example.com")
    job = create_job(headers, title="QA Engineer")

    queued_ids = []
    monkeypatch.setattr(resume_uploads, "enqueue_resume_item", queued_ids.append)
    monkeypatch.setattr(resume_uploads, "reserve_resume_uploads", lambda *_: True)

    # 1. Queued resume cannot be reparsed before processing completes.
    queued_upload = client.post(
        f"/jobs/{job['id']}/resumes/",
        headers=headers,
        files={"file": ("scanned.pdf", b"%PDF-1.4\nImageOnly", "application/pdf")},
    )
    assert queued_upload.status_code == 202, queued_upload.text
    scanned_resume_id = queued_upload.json()["id"]

    queued_reparse = client.post(
        f"/jobs/{job['id']}/resumes/{scanned_resume_id}/reparse",
        headers=headers,
    )
    assert queued_reparse.status_code == 409, queued_reparse.text

    # 2. Failed resume (e.g., scanned PDF) cannot be reparsed into "done".
    from app.services.scan_check import OCR_DISABLED_MESSAGE, ScannedPdfError

    def fail_scanned(_path):
        raise ScannedPdfError(OCR_DISABLED_MESSAGE)

    monkeypatch.setattr(parser, "extract_text", fail_scanned)
    process_resume(queued_ids[0])

    failed_reparse = client.post(
        f"/jobs/{job['id']}/resumes/{scanned_resume_id}/reparse",
        headers=headers,
    )
    assert failed_reparse.status_code == 409, failed_reparse.text

    resumes_after = client.get(f"/jobs/{job['id']}/resumes/", headers=headers).json()
    scanned_row = next(row for row in resumes_after if row["id"] == scanned_resume_id)
    assert scanned_row["status"] == "failed"
    assert scanned_row["failure_reason"] == OCR_DISABLED_MESSAGE

    # 3. Reparsing a completed resume marks the existing scoring run stale.
    monkeypatch.setattr(parser, "extract_text", lambda _: "Python SQL QA engineer 4 years")
    monkeypatch.setattr(parser, "parse_resume", lambda _: {"name": "Taylor QA", "years_experience": 4})
    good_upload = client.post(
        f"/jobs/{job['id']}/resumes/",
        headers=headers,
        files={"file": ("taylor.pdf", b"%PDF-1.4\nTaylor QA", "application/pdf")},
    )
    assert good_upload.status_code == 202, good_upload.text
    good_resume_id = good_upload.json()["id"]
    process_resume(queued_ids[1])

    monkeypatch.setattr(
        scoring_runs_service,
        "score_cv",
        lambda *_args, **_kwargs: SimpleNamespace(
            skills=80.0,
            experience=100.0,
            education=100.0,
            semantic=75.0,
            overall=84.5,
            matched_skills=["python", "sql"],
            missing_skills=[],
        ),
    )
    run_resp = client.post(f"/jobs/{job['id']}/scoring-runs/", headers=headers)
    assert run_resp.status_code == 201, run_resp.text

    monkeypatch.setattr(resume_routes, "parse_resume", lambda _: {"name": "Taylor QA", "years_experience": 4})
    ok_reparse = client.post(
        f"/jobs/{job['id']}/resumes/{good_resume_id}/reparse",
        headers=headers,
    )
    assert ok_reparse.status_code == 200, ok_reparse.text

    stale = client.get(f"/jobs/{job['id']}/scoring-runs/latest", headers=headers)
    assert stale.status_code == 404, stale.text
    assert "Resume skills or content changed" in stale.json()["detail"]


def test_scoring_run_persists_and_returns_relevant_vs_total_experience(monkeypatch):
    owner_headers = auth_headers(f"rel_exp_{uuid.uuid4().hex}@example.com")
    job = create_job(
        owner_headers,
        title="Backend Developer",
        description="Build Python REST APIs with FastAPI and PostgreSQL.",
    )

    queued_ids = []
    monkeypatch.setattr(resume_uploads, "enqueue_resume_item", queued_ids.append)
    monkeypatch.setattr(resume_uploads, "reserve_resume_uploads", lambda *_: True)

    cv_text = (
        "Jane Doe\n"
        "EXPERIENCE\n"
        "Junior Backend Developer — Meadowlark\n"
        "Jan 2025 – Jan 2026\n"
        "- Built Python FastAPI endpoints and PostgreSQL migrations.\n"
        "High School History Teacher — Eastgate\n"
        "Jan 2018 – Jan 2024\n"
        "- Taught history classes and graded student essays.\n"
        "EDUCATION\n"
        "Bachelor of Arts\n"
    )
    monkeypatch.setattr(parser, "extract_text", lambda _: cv_text)
    monkeypatch.setattr(
        parser,
        "parse_resume",
        lambda _: {
            "name": "Jane Doe",
            "skills": ["Python", "PostgreSQL"],
            "skills_reviewed": False,
            "years_experience": 7.0,
            "education_level": "bachelor",
            "education_in_progress": None,
        },
    )

    upload = client.post(
        f"/jobs/{job['id']}/resumes/",
        headers=owner_headers,
        files={"file": ("jane.pdf", b"%PDF-1.4\nJane Doe", "application/pdf")},
    )
    assert upload.status_code == 202, upload.text
    process_resume(queued_ids[0])

    import numpy as np

    class RoleMockModel:
        max_seq_length = 128

        class tokenizer:
            @staticmethod
            def encode(text, add_special_tokens=False, **_kwargs):
                return text.split()

            @staticmethod
            def decode(tokens, **_kwargs):
                return " ".join(tokens)

            @staticmethod
            def num_special_tokens_to_add(pair=False):
                return 2

    def fake_encode(texts, normalize_embeddings=True, **_kwargs):
        vecs = []
        for text in texts:
            if "History Teacher" in text:
                v = np.asarray([0.05, 0.9987, 0.0], dtype=float)
            else:
                v = np.asarray([1.0, 0.0, 0.0], dtype=float)
            if normalize_embeddings:
                v = v / np.linalg.norm(v)
            vecs.append(v)
        return np.asarray(vecs, dtype=float)

    from app.services import matcher

    monkeypatch.setattr(matcher, "get_model", lambda: RoleMockModel())
    monkeypatch.setattr(matcher, "encode_texts", fake_encode)

    created = client.post(f"/jobs/{job['id']}/scoring-runs/", headers=owner_headers)
    assert created.status_code == 201, created.text
    row = created.json()["results"][0]
    assert row["experience_years"] == 1.0
    assert row["total_experience_years"] == 7.0
    assert row["experience_score"] == 33.33

    latest = client.get(f"/jobs/{job['id']}/scoring-runs/latest", headers=owner_headers)
    assert latest.status_code == 200, latest.text
    latest_row = latest.json()["results"][0]
    assert latest_row["experience_years"] == 1.0
    assert latest_row["total_experience_years"] == 7.0
    assert latest_row["experience_score"] == 33.33
