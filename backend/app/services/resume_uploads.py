import logging
import os
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException, UploadFile
from redis.exceptions import RedisError
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import settings
from app.models.models import JobPosting, Resume, ResumeBatch, ResumeBatchItem
from app.services.resume_queue import enqueue_resume_item, reserve_resume_uploads
from app.services.storage import get_storage_backend

_DEFAULT_ENQUEUE_RESUME_ITEM = enqueue_resume_item


def _dispatch_resume_enqueue(item_id: int, storage_key: str) -> None:
    if enqueue_resume_item is _DEFAULT_ENQUEUE_RESUME_ITEM:
        enqueue_resume_item(item_id, storage_key=storage_key)
    else:
        enqueue_resume_item(item_id)

logger = logging.getLogger(__name__)
UPLOAD_DIR = Path(__file__).resolve().parents[1] / "uploads"
MAX_FILE_SIZE = 5 * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".docx"}
ALLOWED_MIME_TYPES = {
    ".pdf": {"application/pdf"},
    ".docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
}
GENERIC_MIME_TYPES = {"", "application/octet-stream"}
QUEUE_FAILURE_DETAIL = "Resume queue is unavailable. Try uploading again later."
MIME_FAILURE_DETAIL = "File extension and MIME type must match a supported PDF or DOCX file."
STORAGE_FAILURE_DETAIL = "Resume could not be stored. Try again."
RATE_LIMIT_DETAIL = "Upload rate limit reached. Wait a minute before retrying these files."


class ResumeQueueUnavailable(Exception):
    """Raised when a valid upload cannot be handed off to Redis."""


def _safe_filename(file: UploadFile) -> tuple[str | None, str | None]:
    raw_name = file.filename or ""
    if "\x00" in raw_name:
        return None, "Invalid filename"
    filename = raw_name.replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not filename or len(filename) > 255:
        return None, "Invalid filename"
    extension = os.path.splitext(filename)[1].lower()
    if extension not in ALLOWED_EXTENSIONS:
        return filename, f"Unsupported file type: {extension}"
    return filename, None


def _validate_document(file: UploadFile, extension: str) -> str | None:
    content_type = (file.content_type or "").split(";", 1)[0].strip().lower()
    if (
        content_type not in ALLOWED_MIME_TYPES[extension]
        and content_type not in GENERIC_MIME_TYPES
    ):
        return MIME_FAILURE_DETAIL

    file.file.seek(0)
    prefix = file.file.read(1024)
    file.file.seek(0)
    if extension == ".pdf":
        valid_content = b"%PDF-" in prefix
    else:
        try:
            with zipfile.ZipFile(file.file) as document:
                names = set(document.namelist())
                entries = document.infolist()
                valid_content = (
                    "[Content_Types].xml" in names
                    and "word/document.xml" in names
                    and len(entries) <= 1000
                    and sum(info.file_size for info in entries) <= 25 * 1024 * 1024
                )
        except (OSError, zipfile.BadZipFile):
            valid_content = False
        finally:
            file.file.seek(0)
    return None if valid_content else MIME_FAILURE_DETAIL


def _file_size(file: UploadFile) -> int:
    file.file.seek(0, 2)
    size = file.file.tell()
    file.file.seek(0)
    return size


def _store_upload(file: UploadFile, storage_key: str) -> Path:
    return get_storage_backend(UPLOAD_DIR).store(
        file.file,
        storage_key,
        content_type=getattr(file, "content_type", None),
    )


def _delete_stored_file(path: Path | str | None, item_id: int | None) -> None:
    if path is None:
        return
    try:
        get_storage_backend(UPLOAD_DIR).delete(path)
    except OSError:
        logger.exception("Could not remove queued upload file for batch_item_id=%s", item_id)


def _preflight(files: list[UploadFile], job: JobPosting, db: Session, strict: bool):
    if not files:
        raise HTTPException(400, "No files were sent")
    if len(files) > settings.RESUME_BATCH_MAX_FILES:
        raise HTTPException(
            400,
            f"Too many files: send at most {settings.RESUME_BATCH_MAX_FILES} per request",
        )

    sizes = [_file_size(file) for file in files]
    if sum(sizes) > settings.RESUME_BATCH_MAX_BYTES:
        raise HTTPException(
            413,
            f"Batch too large: total file payload must not exceed "
            f"{settings.RESUME_BATCH_MAX_BYTES // (1024 * 1024)} MiB",
        )

    prepared = []
    valid_count = 0
    seen_filenames: set[str] = set()
    for file, size in zip(files, sizes, strict=True):
        filename, reason = _safe_filename(file)
        if reason is None and size > MAX_FILE_SIZE:
            reason = "File too large (max 5 MiB)"
        extension = os.path.splitext(filename or "")[1].lower()
        if reason is None:
            reason = _validate_document(file, extension)
        if reason is None and filename in seen_filenames:
            reason = "A file with the same name appears more than once in this batch"
        if reason is None and db.query(Resume.id).filter(
            Resume.job_id == job.id,
            Resume.filename == filename,
            Resume.status.in_(("queued", "processing", "done")),
        ).first():
            reason = f"A resume named '{filename}' was already uploaded for this job"
        if reason is None:
            valid_count += 1
            seen_filenames.add(filename)
        elif strict:
            status_code = 413 if reason == "File too large (max 5 MiB)" else 400
            raise HTTPException(status_code, reason)
        prepared.append((file, filename or "unnamed", extension, reason))

    if valid_count:
        pending_count = (
            db.query(func.count(Resume.id))
            .join(JobPosting, JobPosting.id == Resume.job_id)
            .filter(
                JobPosting.organization_id == job.organization_id,
                Resume.status.in_(("queued", "processing")),
            )
            .scalar()
        ) or 0
        if pending_count + valid_count > settings.RESUME_MAX_PENDING_PER_RECRUITER:
            raise HTTPException(
                429,
                "This organization already has too many resumes queued for processing. "
                "Wait for the current queue to finish.",
            )
    return prepared


def _mark_enqueue_failed(
    db: Session,
    item_id: int,
    reason: str,
    expected_storage_key: str | None = None,
) -> bool:
    """Mark an item failed only if this exact queued attempt has not already been claimed."""
    locked = (
        db.query(ResumeBatchItem)
        .filter(ResumeBatchItem.id == item_id)
        .with_for_update()
        .first()
    )
    if (
        locked is None
        or locked.status != "queued"
        or (expected_storage_key is not None and locked.storage_key != expected_storage_key)
    ):
        db.rollback()
        return False
    locked.status = "failed"
    locked.failure_reason = reason
    locked.storage_key = None
    if locked.resume_id is not None:
        resume = (
            db.query(Resume)
            .filter(Resume.id == locked.resume_id)
            .with_for_update()
            .first()
        )
        if resume is not None and resume.status != "done":
            resume.status = "failed"
            resume.failure_reason = reason
    db.commit()
    return True


def submit_resume_batch(
    files: list[UploadFile],
    job: JobPosting,
    db: Session,
    *,
    strict: bool = False,
) -> ResumeBatch:
    prepared = _preflight(files, job, db, strict)
    valid_count = sum(1 for _, _, _, failure in prepared if failure is None)
    rate_limit_failure: str | None = None
    if valid_count:
        try:
            if not reserve_resume_uploads(job.organization_id, valid_count):
                rate_limit_failure = RATE_LIMIT_DETAIL
        except RedisError:
            logger.exception("Could not reserve resume upload rate capacity for job_id=%s", job.id)
            rate_limit_failure = QUEUE_FAILURE_DETAIL
    if strict and rate_limit_failure is not None:
        status_code = 429 if rate_limit_failure == RATE_LIMIT_DETAIL else 503
        raise HTTPException(status_code, rate_limit_failure)

    batch = ResumeBatch(id=str(uuid.uuid4()), job_id=job.id)
    db.add(batch)
    db.commit()
    db.refresh(batch)

    for start in range(0, len(prepared), settings.RESUME_BATCH_CHUNK_SIZE):
        chunk = prepared[start : start + settings.RESUME_BATCH_CHUNK_SIZE]
        for file, filename, extension, failure in chunk:
            if failure is not None:
                db.add(ResumeBatchItem(
                    batch_id=batch.id,
                    filename=filename,
                    status="failed",
                    failure_reason=failure,
                ))
                db.commit()
                continue

            if rate_limit_failure is not None:
                db.add(ResumeBatchItem(
                    batch_id=batch.id,
                    filename=filename,
                    status="failed",
                    failure_reason=rate_limit_failure,
                ))
                db.commit()
                continue

            existing = (
                db.query(Resume)
                .filter(
                    Resume.job_id == job.id,
                    Resume.filename == filename,
                    Resume.status == "failed",
                )
                .with_for_update()
                .first()
            )
            resume = existing or Resume(job_id=job.id, filename=filename)
            resume.status = "queued"
            resume.failure_reason = None
            resume.raw_text = None
            resume.parsed_data = None
            resume.uploaded_at = datetime.now(timezone.utc)

            storage_key = f"{job.id}_{uuid.uuid4().hex}{extension}"
            stored_path = None
            try:
                stored_path = _store_upload(file, storage_key)
                db.add(resume)
                db.flush()
                item = ResumeBatchItem(
                    batch_id=batch.id,
                    resume_id=resume.id,
                    filename=filename,
                    storage_key=storage_key,
                    status="queued",
                )
                db.add(item)
                db.commit()
                db.refresh(item)
            except OSError as exc:
                db.rollback()
                _delete_stored_file(stored_path, None)
                logger.exception("Could not store resume upload for job_id=%s", job.id)
                if strict:
                    raise HTTPException(500, STORAGE_FAILURE_DETAIL) from exc
                db.add(ResumeBatchItem(
                    batch_id=batch.id,
                    filename=filename,
                    status="failed",
                    failure_reason=STORAGE_FAILURE_DETAIL,
                ))
                db.commit()
                continue
            except IntegrityError as exc:
                db.rollback()
                _delete_stored_file(stored_path, None)
                conflict_detail = f"A resume named '{filename}' is already active for this job"
                if strict:
                    raise HTTPException(409, conflict_detail) from exc
                db.add(ResumeBatchItem(
                    batch_id=batch.id,
                    filename=filename,
                    status="failed",
                    failure_reason=conflict_detail,
                ))
                db.commit()
                continue
            except SQLAlchemyError:
                db.rollback()
                _delete_stored_file(stored_path, None)
                logger.exception("Could not create resume processing record for job_id=%s", job.id)
                raise

            try:
                _dispatch_resume_enqueue(item.id, storage_key)
            except (RedisError, ResumeQueueUnavailable) as exc:
                if _mark_enqueue_failed(db, item.id, QUEUE_FAILURE_DETAIL, storage_key):
                    _delete_stored_file(stored_path, item.id)
                logger.error("Resume queue unavailable for batch_item_id=%s", item.id)
                if strict:
                    raise HTTPException(503, QUEUE_FAILURE_DETAIL) from exc
            except Exception as exc:
                enqueue_failure_detail = "Resume could not be queued. Try uploading again."
                if _mark_enqueue_failed(
                    db,
                    item.id,
                    enqueue_failure_detail,
                    storage_key,
                ):
                    _delete_stored_file(stored_path, item.id)
                logger.exception("Could not enqueue resume batch_item_id=%s", item.id)
                if strict:
                    raise HTTPException(503, enqueue_failure_detail) from exc

    db.refresh(batch)
    return batch


def retry_resume_batch_item(
    file: UploadFile,
    item: ResumeBatchItem,
    job: JobPosting,
    db: Session,
) -> ResumeBatchItem:
    if item.status != "failed":
        raise HTTPException(409, "Only failed resume files can be retried")

    prepared = _preflight([file], job, db, strict=True)
    _, filename, extension, _ = prepared[0]

    # Serialize concurrent retry attempts and in-flight worker transitions on this item.
    locked_item = (
        db.query(ResumeBatchItem)
        .filter(ResumeBatchItem.id == item.id)
        .with_for_update()
        .first()
    )
    if locked_item is None:
        raise HTTPException(404, "Resume batch item not found")
    locked_item_id = locked_item.id
    if locked_item.status != "failed":
        db.rollback()
        raise HTTPException(409, "Only failed resume files can be retried")

    try:
        reserved = reserve_resume_uploads(job.organization_id, 1)
    except RedisError as exc:
        db.rollback()
        logger.exception("Could not reserve retry rate capacity for batch_item_id=%s", locked_item_id)
        raise HTTPException(503, QUEUE_FAILURE_DETAIL) from exc
    if not reserved:
        db.rollback()
        raise HTTPException(429, RATE_LIMIT_DETAIL)

    resume = None
    if locked_item.resume_id is not None:
        resume = (
            db.query(Resume)
            .filter(Resume.id == locked_item.resume_id)
            .with_for_update()
            .first()
        )
    if resume is not None and resume.status in {"queued", "processing", "done"}:
        db.rollback()
        raise HTTPException(409, "Only failed resume files can be retried")
    if resume is None:
        resume = (
            db.query(Resume)
            .filter(
                Resume.job_id == job.id,
                Resume.filename == filename,
                Resume.status == "failed",
            )
            .with_for_update()
            .first()
        )
    if resume is None:
        resume = Resume(job_id=job.id, filename=filename)

    previous_storage_key = locked_item.storage_key
    storage_key = f"{job.id}_{uuid.uuid4().hex}{extension}"
    stored_path: Path | None = None
    try:
        stored_path = _store_upload(file, storage_key)
        resume.filename = filename
        resume.status = "queued"
        resume.failure_reason = None
        resume.raw_text = None
        resume.parsed_data = None
        resume.uploaded_at = datetime.now(timezone.utc)
        db.add(resume)
        db.flush()
        locked_item.resume_id = resume.id
        locked_item.filename = filename
        locked_item.storage_key = storage_key
        locked_item.status = "queued"
        locked_item.failure_reason = None
        db.commit()
        db.refresh(locked_item)
    except OSError:
        db.rollback()
        _delete_stored_file(stored_path, locked_item_id)
        logger.exception("Could not store retried resume for batch_item_id=%s", locked_item_id)
        locked_item = db.query(ResumeBatchItem).filter(
            ResumeBatchItem.id == locked_item_id
        ).with_for_update().one()
        locked_item.status = "failed"
        locked_item.failure_reason = STORAGE_FAILURE_DETAIL
        db.commit()
        return locked_item
    except IntegrityError as exc:
        db.rollback()
        _delete_stored_file(stored_path, locked_item_id)
        raise HTTPException(
            409,
            f"A resume named '{filename}' is already active for this job",
        ) from exc
    except SQLAlchemyError:
        db.rollback()
        _delete_stored_file(stored_path, locked_item_id)
        logger.exception("Could not record retried resume for batch_item_id=%s", locked_item_id)
        raise

    if previous_storage_key and previous_storage_key != storage_key and Path(previous_storage_key).name == previous_storage_key:
        _delete_stored_file(UPLOAD_DIR / previous_storage_key, locked_item_id)

    try:
        _dispatch_resume_enqueue(locked_item_id, storage_key)
    except (RedisError, ResumeQueueUnavailable):
        if _mark_enqueue_failed(db, locked_item_id, QUEUE_FAILURE_DETAIL, storage_key):
            _delete_stored_file(stored_path, locked_item_id)
    except Exception:
        if _mark_enqueue_failed(
            db,
            locked_item_id,
            "Resume could not be queued. Try uploading again.",
            storage_key,
        ):
            _delete_stored_file(stored_path, locked_item_id)
        logger.exception("Could not enqueue retried resume batch_item_id=%s", locked_item_id)

    db.refresh(locked_item)
    return locked_item
