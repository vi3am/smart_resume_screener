import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.config import settings
from app.models.models import (
    AuthOtpChallenge,
    MatchScore,
    RefreshToken,
    Resume,
    ResumeBatch,
    ScoringResult,
)

logger = logging.getLogger(__name__)
UPLOAD_NAME = re.compile(r"\d+_[0-9a-f]{32}\.(?:pdf|docx)\Z")


def delete_resume_data(db: Session, resume: Resume) -> None:
    db.query(ScoringResult).filter(
        ScoringResult.resume_id == resume.id
    ).delete(synchronize_session=False)
    db.query(MatchScore).filter(
        MatchScore.resume_id == resume.id
    ).delete(synchronize_session=False)
    db.delete(resume)


def delete_expired_resumes(db: Session, now: datetime | None = None) -> int:
    current_time = now or datetime.now(timezone.utc)
    cutoff = current_time - timedelta(days=settings.RESUME_RETENTION_DAYS)
    expired_ids = [
        resume_id
        for (resume_id,) in db.query(Resume.id).filter(Resume.uploaded_at < cutoff).all()
    ]
    if not expired_ids:
        return 0

    total_deleted = 0
    for start in range(0, len(expired_ids), 500):
        chunk = expired_ids[start : start + 500]
        db.query(ScoringResult).filter(
            ScoringResult.resume_id.in_(chunk)
        ).delete(synchronize_session=False)
        db.query(MatchScore).filter(
            MatchScore.resume_id.in_(chunk)
        ).delete(synchronize_session=False)
        total_deleted += int(
            db.query(Resume)
            .filter(Resume.id.in_(chunk))
            .delete(synchronize_session=False)
        )
    return total_deleted


def delete_expired_batches(db: Session, now: datetime | None = None) -> int:
    current_time = now or datetime.now(timezone.utc)
    cutoff = current_time - timedelta(days=settings.RESUME_RETENTION_DAYS)
    return (
        db.query(ResumeBatch)
        .filter(ResumeBatch.created_at < cutoff)
        .delete(synchronize_session=False)
    )


def delete_expired_upload_files(
    upload_dir: Path,
    now: datetime | None = None,
    *,
    max_age_hours: int | None = None,
) -> int:
    """Remove orphaned raw upload files older than the orphan retention window."""
    current_time = now or datetime.now(timezone.utc)
    age_hours = settings.RESUME_ORPHAN_UPLOAD_HOURS if max_age_hours is None else max_age_hours
    cutoff_timestamp = (current_time - timedelta(hours=age_hours)).timestamp()
    if not upload_dir.exists():
        return 0

    deleted = 0
    for path in upload_dir.iterdir():
        if path.is_symlink() or not UPLOAD_NAME.fullmatch(path.name) or not path.is_file():
            continue
        try:
            mtime = path.stat().st_mtime
        except FileNotFoundError:
            continue
        if mtime < cutoff_timestamp:
            try:
                path.unlink(missing_ok=True)
                deleted += 1
            except OSError as exc:
                logger.warning(
                    "Could not delete expired upload file %s: %s",
                    path.name,
                    type(exc).__name__,
                )
    return deleted


def delete_expired_auth_artifacts(
    db: Session,
    now: datetime | None = None,
) -> tuple[int, int]:
    """Prune expired/old-revoked refresh tokens and expired OTP challenge rows."""
    current_time = now or datetime.now(timezone.utc)
    revoked_cutoff = current_time - timedelta(days=7)
    otp_cutoff = current_time - timedelta(days=1)

    deleted_tokens = int(
        db.query(RefreshToken)
        .filter(
            or_(
                RefreshToken.expires_at < current_time,
                RefreshToken.revoked_at < revoked_cutoff,
            )
        )
        .delete(synchronize_session=False)
        or 0
    )
    deleted_challenges = int(
        db.query(AuthOtpChallenge)
        .filter(AuthOtpChallenge.expires_at < otp_cutoff)
        .delete(synchronize_session=False)
        or 0
    )
    return deleted_tokens, deleted_challenges


def run_retention_sweep(
    db: Session,
    upload_dir: Path,
    now: datetime | None = None,
) -> dict[str, int]:
    """Run all retention cleanup tasks, commit DB deletions, then prune orphan files."""
    deleted_resumes = int(delete_expired_resumes(db, now=now))
    deleted_batches = int(delete_expired_batches(db, now=now))
    deleted_tokens, deleted_challenges = delete_expired_auth_artifacts(db, now=now)
    db.commit()
    deleted_files = int(delete_expired_upload_files(upload_dir, now=now))
    return {
        "resumes": deleted_resumes,
        "batches": deleted_batches,
        "refresh_tokens": deleted_tokens,
        "otp_challenges": deleted_challenges,
        "files": deleted_files,
    }
