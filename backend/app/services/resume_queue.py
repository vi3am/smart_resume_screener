import logging

from redis import Redis
from rq import Queue
from rq.job import Job

from app.config import settings
from app.models.models import ResumeBatchItem
from app.services.resume_processing import mark_item_failed, process_resume

logger = logging.getLogger(__name__)


def get_redis_connection() -> Redis:
    return Redis.from_url(settings.RESUME_QUEUE_REDIS_URL)


def get_resume_queue(connection: Redis | None = None) -> Queue:
    return Queue(
        settings.RESUME_QUEUE_NAME,
        connection=connection or get_redis_connection(),
        default_timeout=settings.RESUME_PROCESSING_TIMEOUT_SECONDS,
    )


def enqueue_resume_item(item_id: int) -> None:
    queue = get_resume_queue()
    queue.enqueue(
        process_resume,
        item_id,
        job_id=f"resume-item-{item_id}",
        job_timeout=settings.RESUME_PROCESSING_TIMEOUT_SECONDS,
        on_failure=resume_job_failed,
        description=f"Process resume batch item {item_id}",
    )


def resume_job_failed(job: Job, connection, exc_type, exc_value, traceback) -> None:
    item_id = int(job.args[0])
    reason = "Resume processing exceeded its time limit or the worker stopped unexpectedly."
    logger.error(
        "Resume queue job failed for batch_item_id=%s exception=%s",
        item_id,
        getattr(exc_type, "__name__", "unknown"),
    )
    mark_item_failed(item_id, reason)


def resume_job_killed(job: Job, retpid: int, ret_val: int, rusage) -> None:
    item_id = int(job.args[0])
    logger.error(
        "Resume queue workhorse exited unexpectedly for batch_item_id=%s pid=%s exit_code=%s",
        item_id,
        retpid,
        ret_val,
    )
    mark_item_failed(
        item_id,
        "Resume processing was interrupted. Upload the file again.",
    )


def enqueue_pending_resume_items() -> int:
    """Recover DB-committed queued items if the API stopped before enqueueing."""
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        pending_ids = [
            item_id
            for (item_id,) in db.query(ResumeBatchItem.id)
            .filter(ResumeBatchItem.status == "queued")
            .order_by(ResumeBatchItem.id)
            .all()
        ]
    finally:
        db.close()

    queue = get_resume_queue()
    enqueued = 0
    for item_id in pending_ids:
        job_id = f"resume-item-{item_id}"
        existing = queue.fetch_job(job_id)
        if existing is not None and existing.get_status() in {
            "queued", "started", "deferred", "scheduled"
        }:
            continue
        if existing is not None:
            existing.delete()
        queue.enqueue(
            process_resume,
            item_id,
            job_id=job_id,
            job_timeout=settings.RESUME_PROCESSING_TIMEOUT_SECONDS,
            on_failure=resume_job_failed,
            description=f"Process resume batch item {item_id}",
        )
        enqueued += 1
    return enqueued


def fail_interrupted_resume_items() -> int:
    """Mark work left processing by a previously stopped worker as failed."""
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        item_ids = [
            item_id
            for (item_id,) in db.query(ResumeBatchItem.id)
            .filter(ResumeBatchItem.status == "processing")
            .order_by(ResumeBatchItem.id)
            .all()
        ]
    finally:
        db.close()

    for item_id in item_ids:
        mark_item_failed(
            item_id,
            "Resume processing was interrupted. Upload the file again.",
        )
    return len(item_ids)
