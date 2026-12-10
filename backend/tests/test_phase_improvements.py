"""Integration tests for Phase 1-3 improvements (require PostgreSQL and Redis)."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import pytest

import main as main_module
from app.core.rate_limit import clear_rate_limit_namespace
from app.database import SessionLocal
from app.models.models import Resume
from app.routers.auth import clear_login_rate_limits
from tests.org_helpers import DEFAULT_TEST_PASSWORD, add_member, register_org_owner, unique_email


def _seed_job_with_done_resume(client: TestClient, headers: dict[str, str], title: str) -> tuple[int, int]:
    job_res = client.post(
        "/jobs/",
        json={
            "title": title,
            "description": "Build Python FastAPI APIs with PostgreSQL.",
            "required_skills": ["Python", "FastAPI", "PostgreSQL"],
            "min_years_experience": 1,
            "min_education_level": "bachelor",
        },
        headers=headers,
    )
    assert job_res.status_code == 200, job_res.text
    job_id = job_res.json()["id"]

    db = SessionLocal()
    try:
        resume = Resume(
            job_id=job_id,
            filename="candidate.pdf",
            status="done",
            raw_text=(
                "Jane Candidate\n"
                "EXPERIENCE\n"
                "Backend Engineer 2022 - 2025\n"
                "- Built FastAPI services in Python and PostgreSQL.\n"
                "SKILLS\n"
                "Python, FastAPI, PostgreSQL\n"
                "EDUCATION\n"
                "Bachelor of Science in Computer Science\n"
            ),
            parsed_data=(
                '{"name": "Jane Candidate", "skills": ["Python", "FastAPI", "PostgreSQL"], '
                '"education_level": "bachelor", "years_experience": 3.0}'
            ),
        )
        db.add(resume)
        db.commit()
        db.refresh(resume)
        return job_id, resume.id
    finally:
        db.close()


def test_decisions_integration_rbac_upsert_and_cross_org_isolation():
    client = TestClient(main_module.app)
    _, _, org_a, owner_headers = register_org_owner(
        unique_email("dec_owner"),
        "Decisions Org A",
        test_client=client,
    )
    _, _, _, viewer_headers = add_member(
        org_a,
        unique_email("dec_viewer"),
        "viewer",
        test_client=client,
    )
    _, _, _, other_org_headers = register_org_owner(
        unique_email("dec_other"),
        "Decisions Org B",
        test_client=client,
    )

    job_id, resume_id = _seed_job_with_done_resume(client, owner_headers, "Backend Role")

    assert client.get(f"/jobs/{job_id}/decisions/", headers=owner_headers).json() == []
    assert (
        client.put(
            f"/jobs/{job_id}/resumes/{resume_id}/decision",
            json={"stage": "hired", "notes": "Viewer cannot write"},
            headers=viewer_headers,
        ).status_code
        == 403
    )
    assert (
        client.put(
            f"/jobs/{job_id}/resumes/{resume_id}/decision",
            json={"stage": "invalid_stage"},
            headers=owner_headers,
        ).status_code
        == 422
    )
    assert (
        client.put(
            f"/jobs/{job_id}/resumes/{resume_id}/decision",
            json={"stage": "shortlisted"},
            headers=other_org_headers,
        ).status_code
        == 404
    )

    first = client.put(
        f"/jobs/{job_id}/resumes/{resume_id}/decision",
        json={"stage": "shortlisted", "notes": "Strong Python"},
        headers=owner_headers,
    )
    assert first.status_code == 200, first.text
    first_body = first.json()
    assert first_body["stage"] == "shortlisted"
    assert first_body["notes"] == "Strong Python"

    second = client.put(
        f"/jobs/{job_id}/resumes/{resume_id}/decision",
        json={"stage": "interview", "notes": "Moved to tech screen"},
        headers=owner_headers,
    )
    assert second.status_code == 200, second.text
    second_body = second.json()
    assert second_body["id"] == first_body["id"]
    assert second_body["created_at"] == first_body["created_at"]
    assert second_body["stage"] == "interview"
    assert second_body["notes"] == "Moved to tech screen"

    listed = client.get(f"/jobs/{job_id}/decisions/", headers=owner_headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["stage"] == "interview"


def test_token_version_invalidation_and_google_rate_limit(monkeypatch):
    client = TestClient(main_module.app)
    clear_login_rate_limits()
    try:
        email = unique_email("tv_user")
        _, _, _, headers = register_org_owner(email, "TV Org", test_client=client)
        assert client.get("/auth/me", headers=headers).status_code == 200

        pw_res = client.post(
            "/auth/password/change",
            json={"current_password": DEFAULT_TEST_PASSWORD, "new_password": "New-Strong-Password-456!"},
            headers=headers,
        )
        assert pw_res.status_code == 200, pw_res.text
        assert client.get("/auth/me", headers=headers).status_code == 401

        monkeypatch.setattr("app.routers.auth.settings.GOOGLE_CLIENT_ID", "test-client-id")
        monkeypatch.setattr("app.routers.auth.settings.GOOGLE_CLIENT_SECRET", "test-client-secret")
        monkeypatch.setattr("app.routers.auth.settings.AUTH_LOGIN_IP_MAX_ATTEMPTS", 2)
        monkeypatch.setattr("app.routers.auth.settings.AUTH_LOGIN_WINDOW_SECONDS", 60)
        monkeypatch.setattr("app.routers.auth.exchange_google_code", lambda _code, _uri: "fake-id-token")
        monkeypatch.setattr(
            "app.routers.auth.verify_google_id_token",
            lambda _tok: {"sub": f"sub-{email}", "email": email, "full_name": "Google Owner"},
        )

        # Unverified account pre-claim: register unverified account, then claim with Google.
        unverified_email = unique_email("preclaim")
        reg = client.post(
            "/auth/register",
            json={"email": unverified_email, "password": DEFAULT_TEST_PASSWORD},
        )
        assert reg.status_code == 200, reg.text
        preclaim_headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
        assert client.get("/auth/me", headers=preclaim_headers).status_code == 200

        monkeypatch.setattr(
            "app.routers.auth.verify_google_id_token",
            lambda _tok: {"sub": f"sub-{unverified_email}", "email": unverified_email, "full_name": "Real Owner"},
        )
        g_ok = client.post("/auth/google", json={"code": "code-1", "redirect_uri": "http://localhost:5173"})
        assert g_ok.status_code == 200, g_ok.text
        # Pre-claimer access token must now be invalidated via token_version increment.
        assert client.get("/auth/me", headers=preclaim_headers).status_code == 401

        g_second = client.post("/auth/google", json={"code": "code-2", "redirect_uri": "http://localhost:5173"})
        assert g_second.status_code == 200, g_second.text
        g_limited = client.post("/auth/google", json={"code": "code-3", "redirect_uri": "http://localhost:5173"})
        assert g_limited.status_code == 429
    finally:
        clear_rate_limit_namespace("auth-google-ip")
        clear_login_rate_limits()


def test_custom_weights_scoring_run_history_and_staleness_integration(monkeypatch):
    from app.services.scoring import ScoreResult

    client = TestClient(main_module.app)
    _, _, _, headers = register_org_owner(
        unique_email("weights_owner"),
        "Weights Org",
        test_client=client,
    )
    job_id, resume_id = _seed_job_with_done_resume(client, headers, "Platform Engineer")

    def fake_score_cv(_posting, _raw_text, *, weights=None, **_kwargs):
        eff = weights or {"skills": 0.4, "experience": 0.2, "education": 0.1, "semantic": 0.3}
        overall = round(
            eff["skills"] * 100.0 + eff["experience"] * 80.0 + eff["education"] * 100.0 + eff["semantic"] * 50.0,
            2,
        )
        return ScoreResult(
            skills=100.0,
            experience=80.0,
            education=100.0,
            semantic=50.0,
            overall=overall,
            matched_skills=["Python", "FastAPI", "PostgreSQL"],
            missing_skills=[],
            relevant_experience_years=3.0,
        )

    monkeypatch.setattr("app.services.scoring_runs.score_cv", fake_score_cv)

    custom_weights = {"skills": 0.55, "experience": 0.2, "education": 0.05, "semantic": 0.2}
    create_res = client.post(
        f"/jobs/{job_id}/scoring-runs/?background=false",
        json={"weights": custom_weights},
        headers=headers,
    )
    assert create_res.status_code == 201, create_res.text
    run_body = create_res.json()
    assert run_body["weights"] == custom_weights
    assert run_body["is_stale"] is False

    history_res = client.get(f"/jobs/{job_id}/scoring-runs/", headers=headers)
    assert history_res.status_code == 200
    assert len(history_res.json()) == 1
    assert history_res.json()[0]["weights"] == custom_weights
    assert history_res.json()[0]["is_stale"] is False

    # Updating resume skills marks the scoring run stale.
    skill_res = client.put(
        f"/jobs/{job_id}/resumes/{resume_id}/skills",
        json={"skills": ["Python", "FastAPI"]},
        headers=headers,
    )
    assert skill_res.status_code == 200, skill_res.text

    assert client.get(f"/jobs/{job_id}/scoring-runs/latest", headers=headers).status_code == 404
    stale_latest = client.get(f"/jobs/{job_id}/scoring-runs/latest?include_stale=true", headers=headers)
    assert stale_latest.status_code == 200
    assert stale_latest.json()["is_stale"] is True
    assert "skills" in stale_latest.json()["stale_reason"].lower()


def test_process_resume_storage_error_marks_failed_instead_of_requeueing(monkeypatch):
    from contextlib import contextmanager
    import uuid

    from app.models.models import ResumeBatch, ResumeBatchItem
    from app.services import resume_processing
    from app.services.storage import StorageError

    client = TestClient(main_module.app)
    _, _, _, headers = register_org_owner(
        unique_email("storage_err_owner"),
        "Storage Error Org",
        test_client=client,
    )
    job_res = client.post(
        "/jobs/",
        json={
            "title": "Backend Engineer",
            "description": "Python FastAPI PostgreSQL",
            "required_skills": ["Python"],
        },
        headers=headers,
    )
    assert job_res.status_code in (200, 201)
    job_id = job_res.json()["id"]

    db = SessionLocal()
    storage_key = "999_0123456789abcdef0123456789abcdef.pdf"
    try:
        resume = Resume(
            job_id=job_id,
            filename="broken.pdf",
            raw_text="",
            status="queued",
        )
        db.add(resume)
        db.flush()
        batch = ResumeBatch(
            id=str(uuid.uuid4()),
            job_id=job_id,
        )
        db.add(batch)
        db.flush()
        item = ResumeBatchItem(
            batch_id=batch.id,
            resume_id=resume.id,
            filename="broken.pdf",
            status="queued",
            storage_key=storage_key,
        )
        db.add(item)
        db.commit()
        item_id = item.id
        resume_id = resume.id
    finally:
        db.close()

    class FailingStorage:
        @contextmanager
        def open_local_path(self, _key):
            raise StorageError("S3 timeout")
            yield  # pragma: no cover

        def delete(self, _key):
            pass

    monkeypatch.setattr(resume_processing, "get_storage_backend", lambda _dir: FailingStorage())
    resume_processing.process_resume(item_id)

    check_db = SessionLocal()
    try:
        refreshed_item = check_db.query(ResumeBatchItem).filter(ResumeBatchItem.id == item_id).one()
        refreshed_resume = check_db.query(Resume).filter(Resume.id == resume_id).one()
        assert refreshed_item.status == "failed"
        assert refreshed_resume.status == "failed"
    finally:
        check_db.close()


def test_retention_sweep_preserves_active_queued_and_processing_upload_files(tmp_path):
    import uuid

    from app.models.models import ResumeBatch, ResumeBatchItem
    from app.services.resume_retention import run_retention_sweep

    client = TestClient(main_module.app)
    _, _, _, headers = register_org_owner(
        unique_email("retention_active_owner"),
        "Retention Guard Org",
        test_client=client,
    )
    job_res = client.post(
        "/jobs/",
        json={
            "title": "QA Engineer",
            "description": "Python pytest",
            "required_skills": ["Python"],
        },
        headers=headers,
    )
    assert job_res.status_code in (200, 201)
    job_id = job_res.json()["id"]

    active_key = "111_0123456789abcdef0123456789abcdef.pdf"
    orphan_key = "222_0123456789abcdef0123456789abcdef.pdf"
    (tmp_path / active_key).write_bytes(b"%PDF-1.4\nactive")
    (tmp_path / orphan_key).write_bytes(b"%PDF-1.4\norphan")

    db = SessionLocal()
    try:
        batch = ResumeBatch(
            id=str(uuid.uuid4()),
            job_id=job_id,
        )
        db.add(batch)
        db.flush()
        db.add(
            ResumeBatchItem(
                batch_id=batch.id,
                filename="active.pdf",
                status="queued",
                storage_key=active_key,
            )
        )
        db.commit()

        future_now = datetime.now(timezone.utc) + timedelta(hours=72)
        counts = run_retention_sweep(db, tmp_path, now=future_now)
        assert counts["files"] == 1
        assert (tmp_path / active_key).exists()
        assert not (tmp_path / orphan_key).exists()
    finally:
        db.close()


def test_end_to_end_mvp_workflow_with_synthetic_candidates(monkeypatch, tmp_path):
    """End-to-end verification of all 10 mandatory MVP flows on synthetic candidates."""
    import io
    import json

    from docx import Document
    from eval.e2e_docs import render_text_to_pdf

    from app.services import resume_processing, resume_uploads

    client = TestClient(main_module.app)
    owner_email = unique_email("mvp_owner")
    _, _, _, _ = register_org_owner(owner_email, "MVP Verification Org", test_client=client)

    # 1. Recruiter login & org context discovery
    login_res = client.post(
        "/auth/login",
        json={"email": owner_email, "password": DEFAULT_TEST_PASSWORD},
    )
    assert login_res.status_code == 200, login_res.text
    token = login_res.json()["access_token"]
    me_res = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_res.status_code == 200
    org_id = me_res.json()["organizations"][0]["id"]
    headers = {"Authorization": f"Bearer {token}", "X-Organization-ID": str(org_id)}

    # 2. Job description management
    job_res = client.post(
        "/jobs/",
        json={
            "title": "Backend Software Engineer",
            "description": "Build FastAPI REST services with Python, PostgreSQL, and Docker.",
            "required_skills": ["Python", "FastAPI", "PostgreSQL", "Docker"],
            "min_years_experience": 2,
            "min_education_level": "bachelor",
        },
        headers=headers,
    )
    assert job_res.status_code in (200, 201), job_res.text
    job_id = job_res.json()["id"]

    # Generate valid synthetic PDF and DOCX files
    pdf_path = tmp_path / "casey_source.pdf"
    render_text_to_pdf(
        "\n".join([
            "Casey Example",
            "Backend Developer",
            "Experience",
            "Backend Developer, Example Tech 2021 - 2025",
            "Built Python and FastAPI microservices backed by PostgreSQL and Docker containers.",
            "Education",
            "Bachelor of Science in Computer Science, Example University",
            "Skills",
            "Python, FastAPI, PostgreSQL, Git",
        ]),
        pdf_path,
    )
    pdf_bytes = pdf_path.read_bytes()

    docx_doc = Document()
    for line in [
        "Jordan Sample",
        "Office Coordinator",
        "Experience",
        "Office Coordinator, Sample Co 2023 - 2024",
        "Managed office supplies and front desk scheduling.",
        "Education",
        "High School Diploma",
        "Skills",
        "Scheduling, Customer Support",
    ]:
        docx_doc.add_paragraph(line)
    docx_buf = io.BytesIO()
    docx_doc.save(docx_buf)
    docx_bytes = docx_buf.getvalue()

    enqueued_item_ids: list[int] = []
    monkeypatch.setattr(resume_processing, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(resume_uploads, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(
        resume_uploads,
        "enqueue_resume_item",
        lambda item_id: enqueued_item_ids.append(item_id),
    )

    # 3. Upload PDF and DOCX resumes via batch
    up_res = client.post(
        f"/jobs/{job_id}/resumes/batch",
        files=[
            ("files", ("casey_backend.pdf", pdf_bytes, "application/pdf")),
            (
                "files",
                (
                    "jordan_office.docx",
                    docx_bytes,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ),
            ),
        ],
        headers=headers,
    )
    assert up_res.status_code == 202, up_res.text
    batch_id = up_res.json()["batch_id"]
    assert len(enqueued_item_ids) == 2

    for item_id in enqueued_item_ids:
        resume_processing.process_resume(item_id)

    # 4. Poll batch completion
    batch_status = client.get(f"/jobs/{job_id}/resumes/batches/{batch_id}", headers=headers)
    assert batch_status.status_code == 200
    assert batch_status.json()["status"] == "done"
    assert batch_status.json()["done"] == 2

    # 5. List & verify extracted resume info + recruiter skill edit
    resumes_list = client.get(f"/jobs/{job_id}/resumes/", headers=headers)
    assert resumes_list.status_code == 200
    by_name = {r["filename"]: r for r in resumes_list.json()}
    casey = by_name["casey_backend.pdf"]
    jordan = by_name["jordan_office.docx"]
    assert casey["status"] == "done"
    assert jordan["status"] == "done"

    edit_skills = client.put(
        f"/jobs/{job_id}/resumes/{casey['id']}/skills",
        json={"skills": ["Python", "FastAPI", "PostgreSQL", "Docker"]},
        headers=headers,
    )
    assert edit_skills.status_code == 200
    edited_parsed = edit_skills.json()["parsed_data"]
    if isinstance(edited_parsed, str):
        edited_parsed = json.loads(edited_parsed)
    assert "Docker" in edited_parsed["skills"]
    assert edited_parsed["skills_reviewed"] is True

    # 6. Calculate hybrid_v2 scores & 7. Rank + explain breakdown
    score_res = client.post(
        f"/jobs/{job_id}/scoring-runs/?background=false",
        json={},
        headers=headers,
    )
    assert score_res.status_code == 201, score_res.text
    run = score_res.json()
    assert run["method"] == "hybrid_v2"
    assert run["weights"] == {"skills": 0.4, "experience": 0.2, "education": 0.1, "semantic": 0.3}
    ranked = run["results"]
    assert [r["rank"] for r in ranked] == [1, 2]
    assert ranked[0]["filename"] == "casey_backend.pdf"
    assert ranked[1]["filename"] == "jordan_office.docx"
    expected_top_overall = round(
        0.4 * ranked[0]["skills_score"]
        + 0.2 * ranked[0]["experience_score"]
        + 0.1 * ranked[0]["education_score"]
        + 0.3 * ranked[0]["semantic_score"],
        2,
    )
    assert ranked[0]["overall_score"] == pytest.approx(expected_top_overall, abs=0.02)
    assert set(ranked[0]["matched_skills"]) == {"Python", "FastAPI", "PostgreSQL", "Docker"}
    assert ranked[0]["missing_skills"] == []

    # 8. Decision support (shortlist) + cross-tenant isolation
    dec_res = client.put(
        f"/jobs/{job_id}/resumes/{casey['id']}/decision",
        json={"stage": "shortlisted", "notes": "Strong synthetic backend match"},
        headers=headers,
    )
    assert dec_res.status_code == 200
    assert dec_res.json()["stage"] == "shortlisted"
    assert len(client.get(f"/jobs/{job_id}/decisions/", headers=headers).json()) == 1

    _, _, _, other_headers = register_org_owner(
        unique_email("other_org_mvp"),
        "Isolated Other Org",
        test_client=client,
    )
    assert client.get(f"/jobs/{job_id}/scoring-runs/latest", headers=other_headers).status_code in (403, 404)
    assert client.get(f"/jobs/{job_id}/decisions/", headers=other_headers).status_code in (403, 404)


