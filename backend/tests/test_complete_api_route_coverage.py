"""Complete API route coverage and cross-cutting security regression tests.

Fills previously uncovered route/scenario gaps across all 49 registered FastAPI
business API endpoints without modifying production code or shared test fixtures.
"""
from datetime import timedelta
import io
import json
import uuid

from docx import Document
from fastapi.testclient import TestClient
import numpy as np
from sqlalchemy.exc import OperationalError

from app.config import settings
from app.core.security import create_access_token
from app.database import SessionLocal, get_db
from app.models.models import Resume, ResumeBatch, ResumeBatchItem
import app.routers.resumes as resumes_router
import app.services.resume_uploads as resume_uploads
import app.services.scoring_runs as scoring_runs_service
from main import app
from tests.org_helpers import (
    DEFAULT_TEST_PASSWORD,
    add_member,
    create_platform_admin,
    register_org_owner,
    unique_email,
)


client = TestClient(app)
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _make_docx_bytes(lines: list[str]) -> bytes:
    doc = Document()
    for line in lines:
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _create_job(headers: dict[str, str], title: str = "Backend Engineer") -> dict:
    resp = client.post(
        "/jobs/",
        json={
            "title": title,
            "description": "Build FastAPI and PostgreSQL backend services.",
            "required_skills": ["Python", "FastAPI", "PostgreSQL"],
            "min_years_experience": 2,
            "min_education_level": "bachelor",
        },
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# A. Health endpoint: GET /
# ---------------------------------------------------------------------------


def test_health_endpoint_connected_and_degraded_database():
    ok_res = client.get("/")
    assert ok_res.status_code == 200
    assert ok_res.json() == {"status": "ok", "database": "connected"}

    class BrokenSession:
        def execute(self, *_args, **_kwargs):
            raise OperationalError("SELECT 1", {}, Exception("db down"))

    def _broken_db():
        yield BrokenSession()

    app.dependency_overrides[get_db] = _broken_db
    try:
        degraded_res = client.get("/")
        assert degraded_res.status_code == 503
        assert degraded_res.json() == {"status": "degraded", "database": "disconnected"}
    finally:
        app.dependency_overrides.pop(get_db, None)


# ---------------------------------------------------------------------------
# B. Authentication cookie attributes, password byte bounds & token edge cases
# ---------------------------------------------------------------------------


def test_auth_cookie_attributes_password_boundaries_and_token_edge_cases(monkeypatch):
    # Invalid email and password length/UTF-8 byte boundaries
    assert (
        client.post(
            "/auth/register",
            json={"email": "not-an-email", "password": DEFAULT_TEST_PASSWORD},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/auth/register",
            json={"email": unique_email("short_pw"), "password": "short7!"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/auth/register",
            json={"email": unique_email("too_long_pw"), "password": "a" * 73},
        ).status_code
        == 422
    )

    # Exact 72-byte boundary succeeds
    email_72 = unique_email("exact72_pw")
    pw_72 = "P" * 72
    monkeypatch.setattr(settings, "DEBUG", True)
    reg_debug = client.post("/auth/register", json={"email": email_72, "password": pw_72})
    assert reg_debug.status_code == 200, reg_debug.text
    cookie_debug = reg_debug.headers.get("set-cookie", "").lower()
    assert "refresh_token=" in cookie_debug
    assert "httponly" in cookie_debug
    assert "samesite=strict" in cookie_debug
    assert "path=/auth" in cookie_debug
    assert "; secure" not in cookie_debug

    # Production config (DEBUG=False) sets Secure attribute on refresh cookie
    monkeypatch.setattr(settings, "DEBUG", False)
    login_prod = client.post("/auth/login", json={"email": email_72, "password": pw_72})
    assert login_prod.status_code == 200, login_prod.text
    cookie_prod = login_prod.headers.get("set-cookie", "").lower()
    assert "httponly" in cookie_prod
    assert "samesite=strict" in cookie_prod
    assert "path=/auth" in cookie_prod
    assert "; secure" in cookie_prod

    # Explicit COOKIE_SECURE override works independently of DEBUG
    monkeypatch.setattr(settings, "COOKIE_SECURE", False)
    login_http_override = client.post("/auth/login", json={"email": email_72, "password": pw_72})
    assert login_http_override.status_code == 200, login_http_override.text
    assert "; secure" not in login_http_override.headers.get("set-cookie", "").lower()

    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "COOKIE_SECURE", True)
    login_https_override = client.post("/auth/login", json={"email": email_72, "password": pw_72})
    assert login_https_override.status_code == 200, login_https_override.text
    assert "; secure" in login_https_override.headers.get("set-cookie", "").lower()
    monkeypatch.setattr(settings, "COOKIE_SECURE", None)

    # Missing refresh cookie -> 401
    fresh_client = TestClient(app)
    assert fresh_client.post("/auth/refresh").status_code == 401

    # Expired and tampered JWTs -> 401 on /auth/me
    expired_token = create_access_token({"sub": email_72}, expires_delta=timedelta(seconds=-5))
    assert (
        fresh_client.get("/auth/me", headers={"Authorization": f"Bearer {expired_token}"}).status_code
        == 401
    )
    assert (
        fresh_client.get("/auth/me", headers={"Authorization": "Bearer not.a.jwt"}).status_code
        == 401
    )


# ---------------------------------------------------------------------------
# C. Organization member role query-param contract & Platform Admin boundary
# ---------------------------------------------------------------------------


def test_member_role_query_param_contract_unknown_org_and_platform_admin_boundary():
    _, _, pa_headers = create_platform_admin(unique_email("cov_pa"))
    _, _, org_id, owner_headers = register_org_owner(unique_email("cov_owner"), "Contract Org")
    _, rec_mid, _, _ = add_member(org_id, unique_email("cov_rec"), "recruiter")

    # PATCH /organizations/{id}/members/{mid} requires query param `role`, NOT JSON body
    json_only = client.patch(
        f"/organizations/{org_id}/members/{rec_mid}",
        json={"role": "viewer"},
        headers=owner_headers,
    )
    assert json_only.status_code == 422

    # Invalid role values in query param return 422
    for invalid_role in ("invalid", "owner", "superadmin"):
        bad = client.patch(
            f"/organizations/{org_id}/members/{rec_mid}",
            params={"role": invalid_role},
            headers=owner_headers,
        )
        assert bad.status_code == 422

    # Platform Admin without organization membership gets 403 on org-scoped endpoints,
    # while still accessing Platform Admin status endpoint
    assert (
        client.get(
            "/jobs/",
            headers={**pa_headers, "X-Organization-ID": str(org_id)},
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/organizations/{org_id}/members",
            headers=pa_headers,
        ).status_code
        == 403
    )
    assert client.get(f"/organizations/{org_id}/status", headers=pa_headers).status_code == 200

    # Unknown organization returns 404 on both org-scoped and PA status endpoints
    unknown_org_id = 99999999
    assert (
        client.get(
            "/jobs/",
            headers={**owner_headers, "X-Organization-ID": str(unknown_org_id)},
        ).status_code
        == 404
    )
    assert (
        client.get(f"/organizations/{unknown_org_id}/status", headers=pa_headers).status_code == 404
    )


# ---------------------------------------------------------------------------
# D. Job validation, viewer restrictions, and delete-with-resumes protection
# ---------------------------------------------------------------------------


def test_job_validation_viewer_restrictions_and_delete_with_attached_resumes():
    _, _, org_id, owner_headers = register_org_owner(unique_email("cov_job_owner"), "Jobs Org")
    _, _, _, recruiter_headers = add_member(org_id, unique_email("cov_job_rec"), "recruiter")
    _, _, _, viewer_headers = add_member(org_id, unique_email("cov_job_view"), "viewer")

    # Validation errors -> 422
    assert (
        client.post(
            "/jobs/",
            json={
                "title": "   ",
                "description": "Valid description",
                "min_education_level": "bachelor",
            },
            headers=owner_headers,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/jobs/",
            json={
                "title": "Valid Title",
                "description": "Valid description",
                "min_education_level": "doctorate",
            },
            headers=owner_headers,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/jobs/",
            json={
                "title": "Valid Title",
                "description": "Valid description",
                "min_years_experience": -1,
            },
            headers=owner_headers,
        ).status_code
        == 422
    )

    job = _create_job(owner_headers, title="Protected Job")
    job_id = job["id"]

    # Viewer cannot create, update, archive, or delete jobs
    assert (
        client.post(
            "/jobs/",
            json={"title": "Blocked", "description": "Viewer cannot write"},
            headers=viewer_headers,
        ).status_code
        == 403
    )
    assert (
        client.put(
            f"/jobs/{job_id}",
            json={"title": "Edited", "description": "Viewer cannot edit"},
            headers=viewer_headers,
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/jobs/{job_id}/archive",
            json={"is_archived": True},
            headers=viewer_headers,
        ).status_code
        == 403
    )
    assert client.delete(f"/jobs/{job_id}", headers=viewer_headers).status_code == 403

    # Recruiter cannot delete jobs (JOB_DELETE_ROLES = owner, admin)
    assert client.delete(f"/jobs/{job_id}", headers=recruiter_headers).status_code == 403

    # Attach a resume -> owner cannot delete job until resumes are removed (400)
    db = SessionLocal()
    try:
        resume = Resume(
            job_id=job_id,
            filename="attached.pdf",
            raw_text="Python FastAPI PostgreSQL",
            parsed_data=json.dumps({"name": "Alex", "skills": ["Python"]}),
            status="done",
        )
        db.add(resume)
        db.commit()
        db.refresh(resume)
        resume_id = resume.id
    finally:
        db.close()

    del_blocked = client.delete(f"/jobs/{job_id}", headers=owner_headers)
    assert del_blocked.status_code == 400
    assert "resume(s) attached" in del_blocked.json()["detail"]

    # Removing the resume allows owner to delete the job
    assert client.delete(f"/jobs/{job_id}/resumes/{resume_id}", headers=owner_headers).status_code == 200
    assert client.delete(f"/jobs/{job_id}", headers=owner_headers).status_code == 200


# ---------------------------------------------------------------------------
# E. Resume upload validation/limits, roles, isolation & deprecated rankings
# ---------------------------------------------------------------------------


def test_resume_upload_limits_validation_roles_isolation_and_deprecated_rankings(monkeypatch):
    _, _, pa_headers = create_platform_admin(unique_email("cov_res_pa"))
    _, _, org_id, owner_headers = register_org_owner(unique_email("cov_res_owner"), "Resume Org A")
    _, _, _, viewer_headers = add_member(org_id, unique_email("cov_res_viewer"), "viewer")
    _, _, _, other_org_headers = register_org_owner(unique_email("cov_res_other"), "Resume Org B")

    job_id = _create_job(owner_headers, title="Platform Engineer")["id"]
    valid_docx = _make_docx_bytes(
        [
            "Jordan Candidate",
            "Senior Backend Engineer, 4 years experience",
            "Bachelor of Science in Computer Science",
            "Skills: Python, FastAPI, PostgreSQL",
        ]
    )

    # 1. File > 5 MiB -> 413 on strict single upload
    oversized_pdf = b"%PDF-1.4\n" + (b"0" * (5 * 1024 * 1024 + 16))
    over_res = client.post(
        f"/jobs/{job_id}/resumes/",
        files={"file": ("huge.pdf", oversized_pdf, "application/pdf")},
        headers=owner_headers,
    )
    assert over_res.status_code == 413

    # 2. Invalid extension, mismatched MIME, and corrupt PDF bytes -> 400
    assert (
        client.post(
            f"/jobs/{job_id}/resumes/",
            files={"file": ("notes.txt", b"hello", "text/plain")},
            headers=owner_headers,
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/jobs/{job_id}/resumes/",
            files={"file": ("wrong_mime.pdf", b"%PDF-1.4 valid", "text/plain")},
            headers=owner_headers,
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/jobs/{job_id}/resumes/",
            files={"file": ("corrupt.pdf", b"NOT_A_PDF_HEADER", "application/pdf")},
            headers=owner_headers,
        ).status_code
        == 400
    )

    # 3. Empty batch -> 400
    assert client.post(f"/jobs/{job_id}/resumes/batch", headers=owner_headers).status_code == 400

    # 4. Batch total payload limit -> 413 (using small monkeypatched threshold)
    monkeypatch.setattr(settings, "RESUME_BATCH_MAX_BYTES", 512)
    assert (
        client.post(
            f"/jobs/{job_id}/resumes/batch",
            files=[("files", ("a.docx", valid_docx, DOCX_MIME))],
            headers=owner_headers,
        ).status_code
        == 413
    )
    monkeypatch.setattr(settings, "RESUME_BATCH_MAX_BYTES", 100 * 1024 * 1024)

    # 5. Rate limit -> 429 on strict single upload
    monkeypatch.setattr(resume_uploads, "reserve_resume_uploads", lambda _org_id, _cnt: False)
    assert (
        client.post(
            f"/jobs/{job_id}/resumes/",
            files={"file": ("rate.docx", valid_docx, DOCX_MIME)},
            headers=owner_headers,
        ).status_code
        == 429
    )
    monkeypatch.setattr(resume_uploads, "reserve_resume_uploads", lambda _org_id, _cnt: True)

    # 6. Pending queue cap -> 429
    monkeypatch.setattr(settings, "RESUME_MAX_PENDING_PER_RECRUITER", 0)
    assert (
        client.post(
            f"/jobs/{job_id}/resumes/",
            files={"file": ("cap.docx", valid_docx, DOCX_MIME)},
            headers=owner_headers,
        ).status_code
        == 429
    )
    monkeypatch.setattr(settings, "RESUME_MAX_PENDING_PER_RECRUITER", 500)

    # Seed a completed resume and completed batch item to test text/reparse/skills/retry/rankings
    db = SessionLocal()
    try:
        resume = Resume(
            job_id=job_id,
            filename="jordan.docx",
            raw_text="Jordan Candidate\nPython FastAPI PostgreSQL\nBachelor of Science\n2020 - 2024",
            parsed_data=json.dumps(
                {
                    "name": "Jordan Candidate",
                    "skills": ["Python"],
                    "skills_reviewed": False,
                    "years_experience": 4.0,
                    "education_level": "bachelor",
                    "education_in_progress": None,
                }
            ),
            status="done",
        )
        db.add(resume)
        db.flush()
        batch = ResumeBatch(id=str(uuid.uuid4()), job_id=job_id)
        db.add(batch)
        db.flush()
        batch_item = ResumeBatchItem(
            batch_id=batch.id,
            resume_id=resume.id,
            filename="jordan.docx",
            status="done",
        )
        db.add(batch_item)
        db.commit()
        resume_id, batch_id, item_id = resume.id, batch.id, batch_item.id
    finally:
        db.close()

    # 7. Retry on a `done` batch item -> 409 Conflict
    retry_done = client.post(
        f"/jobs/{job_id}/resumes/batches/{batch_id}/items/{item_id}/retry",
        files={"file": ("jordan.docx", valid_docx, DOCX_MIME)},
        headers=owner_headers,
    )
    assert retry_done.status_code == 409

    # 8. Viewer blocked (403) on all write resume endpoints
    assert (
        client.post(
            f"/jobs/{job_id}/resumes/",
            files={"file": ("v.docx", valid_docx, DOCX_MIME)},
            headers=viewer_headers,
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/jobs/{job_id}/resumes/batch",
            files=[("files", ("v.docx", valid_docx, DOCX_MIME))],
            headers=viewer_headers,
        ).status_code
        == 403
    )
    assert (
        client.post(f"/jobs/{job_id}/resumes/{resume_id}/reparse", headers=viewer_headers).status_code
        == 403
    )
    assert (
        client.put(
            f"/jobs/{job_id}/resumes/{resume_id}/skills",
            json={"skills": ["Python"]},
            headers=viewer_headers,
        ).status_code
        == 403
    )
    assert (
        client.delete(f"/jobs/{job_id}/resumes/{resume_id}", headers=viewer_headers).status_code
        == 403
    )
    assert (
        client.post(
            f"/jobs/{job_id}/resumes/batches/{batch_id}/items/{item_id}/retry",
            files={"file": ("jordan.docx", valid_docx, DOCX_MIME)},
            headers=viewer_headers,
        ).status_code
        == 403
    )

    # 9. Cross-organization isolation -> 404 across text, reparse, skills, batch, rankings
    assert (
        client.get(f"/jobs/{job_id}/resumes/{resume_id}/text", headers=other_org_headers).status_code
        == 404
    )
    assert (
        client.post(
            f"/jobs/{job_id}/resumes/{resume_id}/reparse", headers=other_org_headers
        ).status_code
        == 404
    )
    assert (
        client.put(
            f"/jobs/{job_id}/resumes/{resume_id}/skills",
            json={"skills": ["Python"]},
            headers=other_org_headers,
        ).status_code
        == 404
    )
    assert (
        client.get(f"/jobs/{job_id}/resumes/batches/{batch_id}", headers=other_org_headers).status_code
        == 404
    )

    # 10. Deprecated GET /jobs/{id}/resumes/rankings: marked deprecated in OpenAPI,
    # works for org member, denies cross-org (404), blocks suspended org (409)
    openapi_rankings = app.openapi()["paths"]["/jobs/{job_id}/resumes/rankings"]["get"]
    assert openapi_rankings.get("deprecated") is True

    monkeypatch.setattr(resumes_router, "score_resumes_batch", lambda _jd, texts: [82.5 for _ in texts])
    rank_ok = client.get(f"/jobs/{job_id}/resumes/rankings", headers=viewer_headers)
    assert rank_ok.status_code == 200
    assert rank_ok.json()[0]["resume_id"] == resume_id
    assert rank_ok.json()[0]["overall_score"] == 82.5
    assert (
        client.get(f"/jobs/{job_id}/resumes/rankings", headers=other_org_headers).status_code == 404
    )
    assert client.get(f"/jobs/{job_id}/resumes/rankings?limit=0", headers=viewer_headers).status_code == 422
    assert client.get(f"/jobs/{job_id}/resumes/rankings?limit=101", headers=viewer_headers).status_code == 422
    assert client.get(f"/jobs/{job_id}/resumes/rankings?offset=-1", headers=viewer_headers).status_code == 422

    from app.services.matcher import ModelInferenceError

    def raise_model_error(_jd, _texts):
        raise ModelInferenceError("model offline")

    monkeypatch.setattr(resumes_router, "score_resumes_batch", raise_model_error)
    assert client.get(f"/jobs/{job_id}/resumes/rankings", headers=viewer_headers).status_code == 503

    # Suspend org -> 409 on rankings, then reactivate
    assert client.post(f"/organizations/{org_id}/suspend", headers=pa_headers).status_code == 200
    assert client.get(f"/jobs/{job_id}/resumes/rankings", headers=viewer_headers).status_code == 409
    assert client.post(f"/organizations/{org_id}/reactivate", headers=pa_headers).status_code == 200


# ---------------------------------------------------------------------------
# F. AI Scoring runs: empty-job 400, viewer 403, hybrid_v2 weights & stale 404
# ---------------------------------------------------------------------------


def test_scoring_runs_empty_job_viewer_guard_hybrid_v2_weights_and_stale_invalidation(monkeypatch):
    _, _, pa_headers = create_platform_admin(unique_email("cov_sc_pa"))
    _, _, org_id, owner_headers = register_org_owner(unique_email("cov_sc_owner"), "Scoring Org A")
    _, _, _, viewer_headers = add_member(org_id, unique_email("cov_sc_viewer"), "viewer")
    _, _, _, other_org_headers = register_org_owner(unique_email("cov_sc_other"), "Scoring Org B")

    job_id = _create_job(owner_headers, title="Data Engineer")["id"]

    # Zero completed resumes -> 400; latest before any run -> 404
    empty_run = client.post(f"/jobs/{job_id}/scoring-runs/", headers=owner_headers)
    assert empty_run.status_code == 400
    assert "No processed" in empty_run.json()["detail"]
    assert client.get(f"/jobs/{job_id}/scoring-runs/latest", headers=owner_headers).status_code == 404

    # Viewer cannot trigger scoring -> 403
    assert client.post(f"/jobs/{job_id}/scoring-runs/", headers=viewer_headers).status_code == 403

    # Seed a completed resume and mock batch embedder deterministically (no model download)
    db = SessionLocal()
    try:
        resume = Resume(
            job_id=job_id,
            filename="scored.docx",
            raw_text="Taylor Dev\nPython FastAPI PostgreSQL\nBachelor of Science\n2020 - 2024",
            parsed_data=json.dumps(
                {
                    "name": "Taylor Dev",
                    "skills": ["Python", "FastAPI"],
                    "skills_reviewed": False,
                    "years_experience": 4.0,
                    "education_level": "bachelor",
                    "education_in_progress": None,
                }
            ),
            status="done",
        )
        db.add(resume)
        db.commit()
        db.refresh(resume)
        resume_id = resume.id
    finally:
        db.close()

    def _fake_batch_embedder(_job_query, _cv_texts):
        return (lambda texts: np.ones((len(texts), 4), dtype=float)), None, None

    monkeypatch.setattr(scoring_runs_service, "build_batch_embedder", _fake_batch_embedder)

    run_res = client.post(f"/jobs/{job_id}/scoring-runs/", headers=owner_headers)
    assert run_res.status_code == 201, run_res.text
    body = run_res.json()
    assert body["method"] == "hybrid_v2"
    assert body["weights"] == {
        "skills": 0.4,
        "experience": 0.2,
        "education": 0.1,
        "semantic": 0.3,
    }
    assert len(body["results"]) == 1
    row = body["results"][0]
    assert row["rank"] == 1
    assert row["resume_id"] == resume_id
    assert set(row["matched_skills"]) == {"Python", "FastAPI"}
    assert row["missing_skills"] == ["PostgreSQL"]
    assert row["required_experience_years"] == 2
    assert row["required_education_level"] == "bachelor"
    assert 0.0 <= row["overall_score"] <= 100.0

    # Latest works for viewer, denies cross-org (404), blocks suspended org (409)
    assert client.get(f"/jobs/{job_id}/scoring-runs/latest", headers=viewer_headers).status_code == 200
    assert (
        client.get(f"/jobs/{job_id}/scoring-runs/latest", headers=other_org_headers).status_code
        == 404
    )
    assert client.post(f"/organizations/{org_id}/suspend", headers=pa_headers).status_code == 200
    assert (
        client.get(f"/jobs/{job_id}/scoring-runs/latest", headers=viewer_headers).status_code == 409
    )
    assert client.post(f"/organizations/{org_id}/reactivate", headers=pa_headers).status_code == 200

    # Editing resume skills invalidates latest run (404 stale message)
    skill_edit = client.put(
        f"/jobs/{job_id}/resumes/{resume_id}/skills",
        json={"skills": ["Python", "FastAPI", "PostgreSQL"]},
        headers=owner_headers,
    )
    assert skill_edit.status_code == 200
    stale = client.get(f"/jobs/{job_id}/scoring-runs/latest", headers=owner_headers)
    assert stale.status_code == 404
    assert "changed" in stale.json()["detail"].lower()


def test_readiness_endpoint_and_pagination_headers(monkeypatch):
    from app.services import resume_queue

    class HealthyRedis:
        def ping(self):
            return True

        def ttl(self, _key):
            return 120

    monkeypatch.setattr(resume_queue, "get_redis_connection", lambda: HealthyRedis())
    ready_res = client.get("/health/ready")
    assert ready_res.status_code == 200
    assert ready_res.json() == {
        "status": "ok",
        "database": "connected",
        "redis": "connected",
        "worker_active": True,
    }
    assert ready_res.headers.get("X-Request-ID")

    def broken_redis():
        raise ConnectionError("redis down")

    monkeypatch.setattr(resume_queue, "get_redis_connection", broken_redis)
    degraded_res = client.get("/health/ready")
    assert degraded_res.status_code == 503
    assert degraded_res.json() == {
        "status": "degraded",
        "database": "connected",
        "redis": "disconnected",
        "worker_active": False,
    }

    _, _, _org_id, owner_headers = register_org_owner(unique_email("cov_pg_owner"), "Pagination Org")
    job_ids = [
        _create_job(owner_headers, title=f"Paged Role {idx}")["id"]
        for idx in range(3)
    ]

    paged_jobs = client.get("/jobs/?limit=2&offset=1", headers=owner_headers)
    assert paged_jobs.status_code == 200
    assert paged_jobs.headers.get("X-Total-Count") == "3"
    assert len(paged_jobs.json()) == 2

    target_job_id = job_ids[0]
    db = SessionLocal()
    try:
        db.add_all([
            Resume(job_id=target_job_id, filename=f"cv_{idx}.pdf", status="done", raw_text="Python developer")
            for idx in range(3)
        ])
        db.commit()
    finally:
        db.close()

    paged_resumes = client.get(f"/jobs/{target_job_id}/resumes/?limit=2&offset=1", headers=owner_headers)
    assert paged_resumes.status_code == 200
    assert paged_resumes.headers.get("X-Total-Count") == "3"
    assert [row["filename"] for row in paged_resumes.json()] == ["cv_1.pdf", "cv_2.pdf"]
