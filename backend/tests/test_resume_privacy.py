import os
import uuid
import zipfile
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from fastapi import UploadFile
from sqlalchemy.orm import sessionmaker
from starlette.datastructures import Headers

from app.config import settings
from app.core.security import hash_password
from app.database import Base, SessionLocal
from app.models.models import (
    JobPosting,
    MatchScore,
    Organization,
    Resume,
    ScoringResult,
    ScoringRun,
    User,
)
from app.routers import resumes as resume_routes
from app.services import parser, resume_uploads
from app.services.resume_processing import process_resume
from app.services import scoring_runs as scoring_runs_service
from app.services.resume_retention import (
    delete_expired_resumes,
    delete_expired_upload_files,
)
from main import app
from tests.org_helpers import isolated_migration_schema, provision_owner_organization


client = TestClient(app)
PASSWORD = "Privacy-Test-Password-123!"


def register(email: str) -> dict[str, str]:
    response = client.post(
        "/auth/register",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    org_id = provision_owner_organization(email)
    return {
        "Authorization": f"Bearer {response.json()['access_token']}",
        "X-Organization-ID": str(org_id),
    }


def create_job(headers: dict[str, str]) -> int:
    response = client.post(
        "/jobs/",
        headers=headers,
        json={
            "title": "Privacy Test Role",
            "description": "A test role for resume deletion coverage.",
            "required_skills": ["python"],
            "min_years_experience": 0,
            "min_education_level": "high_school",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["id"]


def test_upload_checks_mime_and_removes_temporary_file(monkeypatch, tmp_path):
    headers = register(f"privacy_upload_{uuid.uuid4().hex}@example.com")
    job_id = create_job(headers)
    upload_dir = tmp_path / "private_uploads"
    monkeypatch.setattr(resume_routes, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(resume_uploads, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(
        "app.services.resume_processing.UPLOAD_DIR",
        upload_dir,
    )
    queued_ids = []
    monkeypatch.setattr(resume_uploads, "enqueue_resume_item", queued_ids.append)
    monkeypatch.setattr(resume_uploads, "reserve_resume_uploads", lambda *_: True)
    extracted_paths = []

    def fake_extract(path):
        assert isinstance(path, str)
        assert os.path.isfile(path)
        extracted_paths.append(path)
        return "A candidate with Python experience. " * 4

    monkeypatch.setattr(parser, "extract_text", fake_extract)
    monkeypatch.setattr(parser, "parse_resume", lambda _: {"name": "Test Candidate"})

    wrong_mime = client.post(
        f"/jobs/{job_id}/resumes/",
        headers=headers,
        files={"file": ("wrong.pdf", b"%PDF-1.4\ncontent", "text/plain")},
    )
    assert wrong_mime.status_code == 400
    assert "MIME type" in wrong_mime.json()["detail"]
    assert not upload_dir.exists()

    wrong_content = client.post(
        f"/jobs/{job_id}/resumes/",
        headers=headers,
        files={"file": ("wrong.pdf", b"not a PDF", "application/pdf")},
    )
    assert wrong_content.status_code == 400
    assert not upload_dir.exists()

    uploaded = client.post(
        f"/jobs/{job_id}/resumes/",
        headers=headers,
        files={"file": ("../private/candidate.pdf", b"%PDF-1.4\ncontent", "application/pdf")},
    )
    assert uploaded.status_code == 202, uploaded.text
    assert uploaded.json()["filename"] == "candidate.pdf"
    assert len(queued_ids) == 1
    assert len(list(upload_dir.iterdir())) == 1
    process_resume(queued_ids[0])
    assert len(extracted_paths) == 1
    assert not list(upload_dir.iterdir())
    assert os.stat(upload_dir).st_mode & 0o777 == 0o700


def test_resume_delete_is_owner_scoped_and_removes_related_scores(monkeypatch, tmp_path):
    owner_headers = register(f"privacy_owner_{uuid.uuid4().hex}@example.com")
    other_headers = register(f"privacy_other_{uuid.uuid4().hex}@example.com")
    job_id = create_job(owner_headers)

    upload_dir = tmp_path / "delete_uploads"
    monkeypatch.setattr(resume_routes, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(resume_uploads, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr("app.services.resume_processing.UPLOAD_DIR", upload_dir)

    queued_ids = []
    monkeypatch.setattr(resume_uploads, "enqueue_resume_item", queued_ids.append)
    monkeypatch.setattr(resume_uploads, "reserve_resume_uploads", lambda *_: True)
    monkeypatch.setattr(parser, "extract_text", lambda _: "A candidate with Python experience. " * 4)
    monkeypatch.setattr(parser, "parse_resume", lambda _: {"name": "Test Candidate"})
    upload = client.post(
        f"/jobs/{job_id}/resumes/",
        headers=owner_headers,
        files={"file": ("candidate.pdf", b"%PDF-1.4\ncontent", "application/pdf")},
    )
    assert upload.status_code == 202, upload.text
    process_resume(queued_ids[0])
    resume_id = upload.json()["id"]

    def fake_score_cv(*_args, **_kwargs):
        from types import SimpleNamespace

        return SimpleNamespace(
            skills=0.8,
            experience=0.8,
            education=0.8,
            semantic=0.8,
            overall=0.8,
            matched_skills=["python"],
            missing_skills=[],
        )

    monkeypatch.setattr(scoring_runs_service, "score_cv", fake_score_cv)
    scoring = client.post(
        f"/jobs/{job_id}/scoring-runs/",
        headers=owner_headers,
    )
    assert scoring.status_code == 201, scoring.text

    denied = client.delete(
        f"/jobs/{job_id}/resumes/{resume_id}",
        headers=other_headers,
    )
    assert denied.status_code == 404

    deleted = client.delete(
        f"/jobs/{job_id}/resumes/{resume_id}",
        headers=owner_headers,
    )
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True}

    db = SessionLocal()
    try:
        assert db.query(Resume).filter(Resume.id == resume_id).first() is None
        assert db.query(MatchScore).filter(MatchScore.resume_id == resume_id).first() is None
        assert db.query(ScoringResult).filter(ScoringResult.resume_id == resume_id).first() is None
    finally:
        db.close()


def test_docx_validation_rejects_non_word_archives():
    import io

    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        archive.writestr("not-a-word-document.txt", "no resume")
    payload.seek(0)
    upload = UploadFile(
        filename="not-a-docx.docx",
        file=payload,
        headers=Headers({"content-type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}),
    )

    assert resume_uploads._validate_document(upload, ".docx")

    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", "<document/>")
    payload.seek(0)
    valid_upload = UploadFile(
        filename="valid.docx",
        file=payload,
        headers=Headers({"content-type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}),
    )
    assert resume_uploads._validate_document(valid_upload, ".docx") is None


def test_retention_deletes_expired_resume_and_its_scoring_data(monkeypatch):
    now = datetime.now(timezone.utc)
    with isolated_migration_schema(monkeypatch, "ret_one") as (_, _, isolated_engine):
        Base.metadata.create_all(bind=isolated_engine)
        IsolatedSession = sessionmaker(autocommit=False, autoflush=False, bind=isolated_engine)
        db = IsolatedSession()
        try:
            user = User(
                email=f"privacy_expiry_{uuid.uuid4().hex}@example.com",
                hashed_password=hash_password(PASSWORD),
                is_active=True,
            )
            db.add(user)
            db.flush()

            org = Organization(name="Retention Test Org", created_by=user.id)
            db.add(org)
            db.flush()

            job = JobPosting(
                organization_id=org.id,
                recruiter_id=user.id,
                title="Retention Role",
                description="Role for expired resume retention check.",
                required_skills=["python"],
                min_years_experience=0,
                min_education_level="high_school",
            )
            db.add(job)
            db.flush()

            resume = Resume(
                job_id=job.id,
                filename="expired.pdf",
                status="done",
                uploaded_at=now - timedelta(days=settings.RESUME_RETENTION_DAYS + 1),
            )
            db.add(resume)
            db.flush()
            resume_id = resume.id

            run = ScoringRun(
                job_id=job.id,
                method="hybrid_v2",
                weights={"skills": 0.4, "experience": 0.2, "education": 0.1, "semantic": 0.3},
                resume_count=1,
            )
            db.add(run)
            db.flush()

            db.add_all([
                MatchScore(resume_id=resume_id, overall_score=0.8),
                ScoringResult(
                    scoring_run_id=run.id,
                    resume_id=resume_id,
                    skills_score=0.8,
                    experience_score=0.8,
                    education_score=0.8,
                    semantic_score=0.8,
                    overall_score=0.8,
                    matched_skills=["python"],
                    missing_skills=[],
                ),
            ])
            db.commit()

            assert delete_expired_resumes(db, now=now) == 1
            db.commit()
            assert db.query(Resume).filter(Resume.id == resume_id).first() is None
            assert db.query(MatchScore).filter(MatchScore.resume_id == resume_id).first() is None
            assert db.query(ScoringResult).filter(ScoringResult.resume_id == resume_id).first() is None
        finally:
            db.close()


def test_stale_file_cleanup_only_removes_expired_app_uploads(tmp_path):
    now = datetime.now(timezone.utc)
    old_upload = tmp_path / "12_0123456789abcdef0123456789abcdef.pdf"
    recent_upload = tmp_path / "12_1123456789abcdef0123456789abcdef.docx"
    unrelated = tmp_path / "keep-me.pdf"
    for path in (old_upload, recent_upload, unrelated):
        path.write_bytes(b"test")
    old_timestamp = (now - timedelta(days=settings.RESUME_RETENTION_DAYS + 1)).timestamp()
    os.utime(old_upload, (old_timestamp, old_timestamp))
    os.utime(unrelated, (old_timestamp, old_timestamp))

    assert delete_expired_upload_files(tmp_path, now=now) == 1
    assert not old_upload.exists()
    assert recent_upload.exists()
    assert unrelated.exists()


def test_orphan_upload_cleanup_uses_24h_window_instead_of_180_days(tmp_path):
    now = datetime.now(timezone.utc)
    orphan_25h = tmp_path / "12_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.pdf"
    active_1h = tmp_path / "12_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb.pdf"
    for path in (orphan_25h, active_1h):
        path.write_bytes(b"pdf")
    ts_25h = (now - timedelta(hours=25)).timestamp()
    ts_1h = (now - timedelta(hours=1)).timestamp()
    os.utime(orphan_25h, (ts_25h, ts_25h))
    os.utime(active_1h, (ts_1h, ts_1h))

    assert delete_expired_upload_files(tmp_path, now=now) == 1
    assert not orphan_25h.exists()
    assert active_1h.exists()


def test_retention_batch_deletes_multiple_resumes_and_skips_symlinks(monkeypatch, tmp_path):
    now = datetime.now(timezone.utc)
    target = tmp_path / "real-target.txt"
    target.write_bytes(b"keep")
    symlink_upload = tmp_path / "12_2123456789abcdef0123456789abcdef.pdf"
    symlink_upload.symlink_to(target)

    with isolated_migration_schema(monkeypatch, "ret_batch") as (_, _, isolated_engine):
        Base.metadata.create_all(bind=isolated_engine)
        IsolatedSession = sessionmaker(autocommit=False, autoflush=False, bind=isolated_engine)
        db = IsolatedSession()
        try:
            user = User(
                email=f"privacy_batch_{uuid.uuid4().hex}@example.com",
                hashed_password=hash_password(PASSWORD),
                is_active=True,
            )
            db.add(user)
            db.flush()

            org = Organization(name="Retention Batch Org", created_by=user.id)
            db.add(org)
            db.flush()

            job = JobPosting(
                organization_id=org.id,
                recruiter_id=user.id,
                title="Retention Batch Role",
                description="Role for batch expired resume retention check.",
                required_skills=["python"],
                min_years_experience=0,
                min_education_level="high_school",
            )
            db.add(job)
            db.flush()

            r1 = Resume(
                job_id=job.id,
                filename="old1.pdf",
                status="done",
                uploaded_at=now - timedelta(days=settings.RESUME_RETENTION_DAYS + 2),
            )
            r2 = Resume(
                job_id=job.id,
                filename="old2.pdf",
                status="done",
                uploaded_at=now - timedelta(days=settings.RESUME_RETENTION_DAYS + 1),
            )
            r_fresh = Resume(
                job_id=job.id,
                filename="fresh.pdf",
                status="done",
                uploaded_at=now,
            )
            db.add_all([r1, r2, r_fresh])
            db.flush()
            db.add_all([
                MatchScore(resume_id=r1.id, overall_score=0.5),
                MatchScore(resume_id=r2.id, overall_score=0.6),
                MatchScore(resume_id=r_fresh.id, overall_score=0.9),
            ])
            db.commit()
            expired_ids = [r1.id, r2.id]
            fresh_id = r_fresh.id

            deleted = delete_expired_resumes(db, now=now)
            db.commit()

            assert deleted == 2
            assert db.query(Resume).filter(Resume.id.in_(expired_ids)).count() == 0
            assert db.query(MatchScore).filter(MatchScore.resume_id.in_(expired_ids)).count() == 0
            assert db.query(Resume).filter(Resume.id == fresh_id).count() == 1
            assert delete_expired_upload_files(tmp_path, now=now) == 0
            assert symlink_upload.is_symlink()
            assert target.exists()
        finally:
            db.close()


def test_delete_expired_auth_artifacts_prunes_expired_and_keeps_active():
    from app.models.models import AuthOtpChallenge, RefreshToken
    from app.services.resume_retention import delete_expired_auth_artifacts

    now = datetime.now(timezone.utc)
    email = f"auth_prune_{uuid.uuid4().hex}@example.com"
    db = SessionLocal()
    try:
        user = User(email=email, hashed_password=hash_password(PASSWORD))
        db.add(user)
        db.flush()

        expired_tok = RefreshToken(
            user_id=user.id,
            token_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            family_id=str(uuid.uuid4()),
            expires_at=now - timedelta(minutes=5),
        )
        old_revoked_tok = RefreshToken(
            user_id=user.id,
            token_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            family_id=str(uuid.uuid4()),
            expires_at=now + timedelta(days=20),
            revoked_at=now - timedelta(days=8),
        )
        active_tok = RefreshToken(
            user_id=user.id,
            token_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            family_id=str(uuid.uuid4()),
            expires_at=now + timedelta(days=20),
        )
        expired_otp = AuthOtpChallenge(
            id=str(uuid.uuid4()),
            email=email,
            user_id=user.id,
            purpose="login_2fa",
            code_hash="a" * 64,
            expires_at=now - timedelta(days=2),
        )
        fresh_otp = AuthOtpChallenge(
            id=str(uuid.uuid4()),
            email=email,
            user_id=user.id,
            purpose="login_2fa",
            code_hash="b" * 64,
            expires_at=now + timedelta(minutes=5),
        )
        db.add_all([expired_tok, old_revoked_tok, active_tok, expired_otp, fresh_otp])
        db.commit()
        expired_token_ids = [expired_tok.id, old_revoked_tok.id]
        active_token_id = active_tok.id
        expired_otp_id = expired_otp.id
        fresh_otp_id = fresh_otp.id

        deleted_tokens, deleted_challenges = delete_expired_auth_artifacts(db, now=now)
        db.commit()

        assert deleted_tokens >= 2
        assert deleted_challenges >= 1
        assert db.query(RefreshToken).filter(RefreshToken.id == active_token_id).count() == 1
        assert db.query(RefreshToken).filter(RefreshToken.id.in_(expired_token_ids)).count() == 0
        assert db.query(AuthOtpChallenge).filter(AuthOtpChallenge.id == fresh_otp_id).count() == 1
        assert db.query(AuthOtpChallenge).filter(AuthOtpChallenge.id == expired_otp_id).count() == 0
    finally:
        db.close()
