import json
import logging
from pathlib import Path

from sqlalchemy import update
from sqlalchemy.orm import Session
try:
    from rq.timeouts import BaseTimeoutException
except ImportError:  # pragma: no cover - defensive fallback if rq is unavailable
    class BaseTimeoutException(Exception):
        pass

from app.database import SessionLocal
from app.models.models import Resume, ResumeBatch, ResumeBatchItem
from app.services.scan_check import ScannedPdfError, UnreadableResumeError
from app.services.storage import get_storage_backend

logger = logging.getLogger(__name__)
UPLOAD_DIR = Path(__file__).resolve().parents[1] / "uploads"
GENERIC_FAILURE = "Resume processing failed. Upload a valid, readable PDF or DOCX file."
TIMEOUT_FAILURE = "Resume processing exceeded its time limit. Try uploading a simpler or smaller PDF/DOCX."


def _stored_path(storage_key: str | None) -> Path | None:
    if not storage_key or Path(storage_key).name != storage_key:
        return None
    return UPLOAD_DIR / storage_key


def _set_failed(db: Session, item: ResumeBatchItem, reason: str, resume: Resume | None = None) -> None:
    item.status = "failed"
    item.failure_reason = reason
    item.storage_key = None
    target_resume = resume if resume is not None else item.resume
    if target_resume is not None and target_resume.status != "done":
        target_resume.status = "failed"
        target_resume.failure_reason = reason
    db.commit()


def _remove_file(path: Path | str | None, item_id: int | None) -> None:
    if path is None:
        return
    try:
        get_storage_backend(UPLOAD_DIR).delete(path)
    except OSError:
        logger.exception("Could not remove queued resume file for batch_item_id=%s", item_id)


def remove_upload_files(entries: list[tuple[Path, int]]) -> None:
    for path, item_id in entries:
        _remove_file(path, item_id)


def mark_item_failed(
    item_id: int,
    reason: str,
    *,
    expected_storage_key: str | None = None,
) -> None:
    db = SessionLocal()
    path: Path | None = None
    try:
        # Serialize failure callbacks and preserve terminal or newer-attempt item states.
        item = (
            db.query(ResumeBatchItem)
            .filter(ResumeBatchItem.id == item_id)
            .with_for_update()
            .first()
        )
        if item is None or item.status in {"done", "failed"}:
            return
        if expected_storage_key is not None and item.storage_key != expected_storage_key:
            db.rollback()
            return
        resume = None
        if item.resume_id is not None:
            resume = (
                db.query(Resume)
                .filter(Resume.id == item.resume_id)
                .with_for_update()
                .first()
            )
        path = _stored_path(item.storage_key)
        _set_failed(db, item, reason, resume=resume)
    except Exception:
        db.rollback()
        logger.exception("Could not record resume processing failure for batch_item_id=%s", item_id)
        raise
    finally:
        db.close()
        _remove_file(path, item_id)


def _fence_batch_items(items: list[ResumeBatchItem]) -> list[tuple[Path, int]]:
    paths_to_remove: list[tuple[Path, int]] = []
    for item in items:
        was_queued = item.status == "queued"
        path = _stored_path(item.storage_key)
        item.status = "failed"
        item.failure_reason = (
            "Resume was deleted before processing."
            if was_queued
            else "Resume was deleted while processing."
        )
        item.storage_key = None
        if was_queued and path is not None:
            paths_to_remove.append((path, item.id))
    return paths_to_remove


def cancel_queued_resume(db: Session, resume: Resume) -> list[tuple[Path, int]]:
    """Fence queued and in-flight batch items for a resume being deleted.

    Returns queued upload paths to unlink only after the DB transaction commits.
    In-flight processing files remain until the worker finishes and unlinks its
    own claimed path in its finally block.
    """
    items = (
        db.query(ResumeBatchItem)
        .filter(
            ResumeBatchItem.resume_id == resume.id,
            ResumeBatchItem.status.in_(("queued", "processing")),
        )
        .order_by(ResumeBatchItem.id)
        .with_for_update()
        .all()
    )
    return _fence_batch_items(items)


def cancel_queued_resumes_for_job(db: Session, job_id: int) -> list[tuple[Path, int]]:
    """Lock all job batch items and fence queued or in-flight ones during bulk deletion."""
    job_batch_ids = db.query(ResumeBatch.id).filter(ResumeBatch.job_id == job_id)
    items = (
        db.query(ResumeBatchItem)
        .filter(ResumeBatchItem.batch_id.in_(job_batch_ids))
        .order_by(ResumeBatchItem.id)
        .with_for_update()
        .all()
    )
    active_items = [item for item in items if item.status in {"queued", "processing"}]
    return _fence_batch_items(active_items)


def _lock_claimed_item(
    db: Session,
    item_id: int,
    claimed_storage_key: str | None,
) -> tuple[ResumeBatchItem | None, Resume | None]:
    """Re-acquire the batch item under FOR UPDATE and verify this worker still owns it."""
    item = (
        db.query(ResumeBatchItem)
        .filter(ResumeBatchItem.id == item_id)
        .with_for_update()
        .first()
    )
    if (
        item is None
        or item.status != "processing"
        or item.storage_key != claimed_storage_key
    ):
        return None, None
    if item.resume_id is None:
        return item, None
    resume = (
        db.query(Resume)
        .filter(Resume.id == item.resume_id)
        .with_for_update()
        .first()
    )
    return item, resume


def process_resume(item_id: int, expected_storage_key: str | None = None) -> None:
    db = SessionLocal()
    path: Path | None = None
    cleanup_path: Path | None = None
    claimed_storage_key: str | None = None
    try:
        # Atomically claim one queued item (optionally fenced to a specific attempt).
        # A duplicate delivery or stale attempt can only claim a matching row once.
        claim_filters = [
            ResumeBatchItem.id == item_id,
            ResumeBatchItem.status == "queued",
        ]
        if expected_storage_key is not None:
            claim_filters.append(ResumeBatchItem.storage_key == expected_storage_key)
        claim = db.execute(
            update(ResumeBatchItem)
            .where(*claim_filters)
            .values(status="processing")
            .returning(ResumeBatchItem.storage_key)
        ).one_or_none()
        if claim is None:
            return

        claimed_storage_key = claim.storage_key
        path = _stored_path(claimed_storage_key)
        item, resume = _lock_claimed_item(db, item_id, claimed_storage_key)
        if item is None:
            db.rollback()
            return
        if resume is None or path is None or claimed_storage_key is None:
            cleanup_path = path
            _set_failed(
                db,
                item,
                "Queued resume file is unavailable. Upload the file again.",
                resume=resume,
            )
            return

        # Commit the processing transition before external storage I/O so
        # transport/storage exceptions cannot roll the claimed item back to "queued".
        resume.status = "processing"
        db.commit()

        storage = get_storage_backend(UPLOAD_DIR)
        try:
            with storage.open_local_path(claimed_storage_key) as local_path:
                cleanup_path = path

                from app.services import parser

                extraction_warnings: list[str] = []
                if parser.extract_text is parser._DEFAULT_EXTRACT_TEXT:
                    raw_text, extraction_warnings = parser.extract_text_with_warnings(str(local_path))
                else:
                    raw_text = parser.extract_text(str(local_path))
                raw_text = raw_text.replace("\x00", "")
                if parser.parse_resume is parser._DEFAULT_PARSE_RESUME and extraction_warnings:
                    parsed = parser.parse_resume(raw_text, extra_warnings=extraction_warnings)
                else:
                    parsed = parser.parse_resume(raw_text)
        except FileNotFoundError:
            db.rollback()
            db.expire_all()
            item, resume = _lock_claimed_item(db, item_id, claimed_storage_key)
            if item is not None:
                cleanup_path = path
                _set_failed(
                    db,
                    item,
                    "Queued resume file is unavailable. Upload the file again.",
                    resume=resume,
                )
            return

        # Fence final completion against concurrent deletion, timeout, or retry.
        db.expire_all()
        item, resume = _lock_claimed_item(db, item_id, claimed_storage_key)
        if item is None or resume is None:
            db.rollback()
            return

        resume.raw_text = raw_text
        resume.parsed_data = json.dumps(parsed)
        resume.status = "done"
        resume.failure_reason = None
        item.status = "done"
        item.failure_reason = None
        item.storage_key = None
        db.commit()
    except ScannedPdfError as exc:
        db.rollback()
        db.expire_all()
        item, resume = _lock_claimed_item(db, item_id, claimed_storage_key)
        if item is not None:
            cleanup_path = path
            _set_failed(db, item, str(exc), resume=resume)
    except UnreadableResumeError as exc:
        db.rollback()
        db.expire_all()
        item, resume = _lock_claimed_item(db, item_id, claimed_storage_key)
        if item is not None:
            cleanup_path = path
            _set_failed(db, item, str(exc), resume=resume)
    except BaseTimeoutException:
        db.rollback()
        logger.error("Resume processing timed out for batch_item_id=%s", item_id)
        db.expire_all()
        item, resume = _lock_claimed_item(db, item_id, claimed_storage_key)
        if item is not None:
            cleanup_path = path
            _set_failed(db, item, TIMEOUT_FAILURE, resume=resume)
        raise
    except Exception:
        db.rollback()
        logger.exception("Resume processing failed for batch_item_id=%s", item_id)
        db.expire_all()
        item, resume = _lock_claimed_item(db, item_id, claimed_storage_key)
        if item is not None:
            cleanup_path = path
            _set_failed(db, item, GENERIC_FAILURE, resume=resume)
    finally:
        db.close()
        _remove_file(cleanup_path, item_id)
