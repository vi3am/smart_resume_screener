import json
import logging
import os
from pathlib import Path

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.models import Resume, ResumeBatchItem
from app.services.scan_check import ScannedPdfError, UnreadableResumeError

logger = logging.getLogger(__name__)
UPLOAD_DIR = Path(__file__).resolve().parents[1] / "uploads"
GENERIC_FAILURE = "Resume processing failed. Upload a valid, readable PDF or DOCX file."


def _stored_path(storage_key: str | None) -> Path | None:
    if not storage_key or Path(storage_key).name != storage_key:
        return None
    return UPLOAD_DIR / storage_key


def _set_failed(db: Session, item: ResumeBatchItem, reason: str) -> None:
    item.status = "failed"
    item.failure_reason = reason
    item.storage_key = None
    if item.resume is not None:
        item.resume.status = "failed"
        item.resume.failure_reason = reason
    db.commit()


def _remove_file(path: Path | None, item_id: int) -> None:
    if path is None:
        return
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.exception("Could not remove queued resume file for batch_item_id=%s", item_id)


def mark_item_failed(item_id: int, reason: str) -> None:
    db = SessionLocal()
    path: Path | None = None
    try:
        # Serialize failure callbacks and preserve terminal item states.
        item = (
            db.query(ResumeBatchItem)
            .filter(ResumeBatchItem.id == item_id)
            .with_for_update()
            .first()
        )
        if item is None or item.status in {"done", "failed"}:
            return
        path = _stored_path(item.storage_key)
        _set_failed(db, item, reason)
    except Exception:
        db.rollback()
        logger.exception("Could not record resume processing failure for batch_item_id=%s", item_id)
        raise
    finally:
        db.close()
        _remove_file(path, item_id)


def cancel_queued_resume(db: Session, resume: Resume) -> None:
    items = db.query(ResumeBatchItem).filter(
        ResumeBatchItem.resume_id == resume.id,
        ResumeBatchItem.status == "queued",
    ).all()
    for item in items:
        path = _stored_path(item.storage_key)
        item.status = "failed"
        item.failure_reason = "Resume was deleted before processing."
        item.storage_key = None
        _remove_file(path, item.id)


def process_resume(item_id: int) -> None:
    db = SessionLocal()
    path: Path | None = None
    try:
        # Atomically claim one queued item. A duplicate delivery can only
        # transition the row from queued once, even if two workers race.
        claim = db.execute(
            update(ResumeBatchItem)
            .where(
                ResumeBatchItem.id == item_id,
                ResumeBatchItem.status == "queued",
            )
            .values(status="processing")
            .returning(ResumeBatchItem.storage_key)
        ).one_or_none()
        if claim is None:
            return

        path = _stored_path(claim.storage_key)
        item = db.query(ResumeBatchItem).filter(ResumeBatchItem.id == item_id).first()
        if item is None:
            raise RuntimeError("Claimed resume batch item disappeared")
        if item.resume is None or path is None or not path.is_file():
            _set_failed(db, item, "Queued resume file is unavailable. Upload the file again.")
            return

        item.resume.status = "processing"
        db.commit()

        from app.services.parser import extract_text, parse_resume

        raw_text = extract_text(str(path))
        parsed = parse_resume(raw_text)
        item.resume.raw_text = raw_text
        item.resume.parsed_data = json.dumps(parsed)
        item.resume.status = "done"
        item.resume.failure_reason = None
        item.status = "done"
        item.failure_reason = None
        item.storage_key = None
        db.commit()
    except ScannedPdfError as exc:
        db.rollback()
        item = db.query(ResumeBatchItem).filter(ResumeBatchItem.id == item_id).first()
        if item is not None and item.status not in {"done", "failed"}:
            _set_failed(db, item, str(exc))
    except UnreadableResumeError as exc:
        db.rollback()
        item = db.query(ResumeBatchItem).filter(ResumeBatchItem.id == item_id).first()
        if item is not None and item.status not in {"done", "failed"}:
            _set_failed(db, item, str(exc))
    except Exception:
        db.rollback()
        logger.exception("Resume processing failed for batch_item_id=%s", item_id)
        item = db.query(ResumeBatchItem).filter(ResumeBatchItem.id == item_id).first()
        if item is not None and item.status not in {"done", "failed"}:
            _set_failed(db, item, GENERIC_FAILURE)
    finally:
        db.close()
        _remove_file(path, item_id)
