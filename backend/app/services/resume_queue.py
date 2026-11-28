import logging
import threading
import uuid

from redis import ConnectionPool, Redis
from rq import Queue
from rq.job import Job

from app.config import settings
from app.models.models import ResumeBatchItem
from app.services.resume_processing import mark_item_failed, process_resume

logger = logging.getLogger(__name__)

_redis_pool_lock = threading.Lock()
_redis_pool: ConnectionPool | None = None
_redis_pool_url: str | None = None


def _get_redis_pool() -> ConnectionPool:
    global _redis_pool, _redis_pool_url
    url = settings.RESUME_QUEUE_REDIS_URL
    if _redis_pool is None or _redis_pool_url != url:
        with _redis_pool_lock:
            if _redis_pool is None or _redis_pool_url != url:
                if _redis_pool is not None:
                    _redis_pool.disconnect()
                timeout = settings.RESUME_QUEUE_SOCKET_TIMEOUT_SECONDS
                _redis_pool = ConnectionPool.from_url(
                    url,
                    socket_connect_timeout=timeout,
                    socket_timeout=timeout,
                )
                _redis_pool_url = url
    return _redis_pool


def reset_redis_pool() -> None:
    """Close and clear the cached Redis connection pool."""
    global _redis_pool, _redis_pool_url
    with _redis_pool_lock:
        if _redis_pool is not None:
            _redis_pool.disconnect()
        _redis_pool = None
        _redis_pool_url = None


def get_redis_connection() -> Redis:
    return Redis(connection_pool=_get_redis_pool())


def get_worker_redis_connection() -> Redis:
    """Dedicated blocking Redis connection for the RQ worker (bounded connect, no read timeout)."""
    return Redis.from_url(
        settings.RESUME_QUEUE_REDIS_URL,
        socket_connect_timeout=settings.RESUME_QUEUE_SOCKET_TIMEOUT_SECONDS,
        socket_timeout=None,
    )


def get_resume_queue(connection: Redis | None = None) -> Queue:
    return Queue(
        settings.RESUME_QUEUE_NAME,
        connection=connection or get_redis_connection(),
        default_timeout=settings.RESUME_PROCESSING_TIMEOUT_SECONDS,
    )


def reserve_resume_uploads(organization_id: int, file_count: int) -> bool:
    """Reserve rolling one-minute upload capacity atomically across API workers."""
    if file_count <= 0:
        return True

    connection = get_redis_connection()
    reservation_id = uuid.uuid4().hex
    script = """
        local key = KEYS[1]
        local server_time = redis.call('TIME')
        local now_ms = tonumber(server_time[1]) * 1000 + math.floor(tonumber(server_time[2]) / 1000)
        local cutoff = now_ms - 60000
        local count = tonumber(ARGV[1])
        local maximum = tonumber(ARGV[2])
        redis.call('ZREMRANGEBYSCORE', key, '-inf', cutoff)
        local current = redis.call('ZCARD', key)
        if current + count > maximum then
            return 0
        end
        for i = 1, count do
            redis.call('ZADD', key, now_ms, ARGV[3] .. ':' .. i)
        end
        redis.call('EXPIRE', key, 120)
        return 1
    """
    return bool(connection.eval(
        script,
        1,
        f"resume-upload-rate:{organization_id}",
        file_count,
        settings.RESUME_MAX_UPLOAD_FILES_PER_MINUTE,
        reservation_id,
    ))


ACTIVE_RQ_STATUSES = frozenset({"queued", "started", "deferred", "scheduled"})


def enqueue_resume_item(item_id: int) -> None:
    queue = get_resume_queue()
    job_id = f"resume-item-{item_id}"
    existing = queue.fetch_job(job_id)
    if existing is not None:
        if existing.get_status() in ACTIVE_RQ_STATUSES:
            return
        existing.delete()
    queue.enqueue(
        process_resume,
        item_id,
        job_id=job_id,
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


def enqueue_pending_resume_items(connection: Redis | None = None) -> int:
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

    queue = get_resume_queue() if connection is None else get_resume_queue(connection)
    enqueued = 0
    for item_id in pending_ids:
        job_id = f"resume-item-{item_id}"
        existing = queue.fetch_job(job_id)
        if existing is not None and existing.get_status() in ACTIVE_RQ_STATUSES:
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
