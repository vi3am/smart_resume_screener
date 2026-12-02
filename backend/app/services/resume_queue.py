import logging
import threading
import time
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
WORKER_REGISTRY_KEY = "resume-workers:active"
LEGACY_SINGLETON_KEY = "resume-worker-singleton"


def register_worker_heartbeat(connection: Redis, worker_id: str, ttl_seconds: float) -> int:
    """Record or refresh an active worker's expiry score and return live fleet count."""
    now = time.time()
    ttl_int = max(1, int(ttl_seconds))
    connection.zremrangebyscore(WORKER_REGISTRY_KEY, "-inf", now)
    connection.zadd(WORKER_REGISTRY_KEY, {worker_id: now + float(ttl_seconds)})
    connection.expire(WORKER_REGISTRY_KEY, ttl_int)
    return int(connection.zcard(WORKER_REGISTRY_KEY) or 0)


def unregister_worker_heartbeat(connection: Redis, worker_id: str) -> None:
    """Remove a gracefully shutting-down worker from the active registry."""
    connection.zrem(WORKER_REGISTRY_KEY, worker_id)


def get_worker_fleet_status(connection: Redis) -> dict[str, bool | int | None]:
    """Return active worker count and TTL, staying compatible with minimal Redis mocks."""
    if hasattr(connection, "zremrangebyscore") and hasattr(connection, "zcard"):
        now = time.time()
        connection.zremrangebyscore(WORKER_REGISTRY_KEY, "-inf", now)
        active_count = int(connection.zcard(WORKER_REGISTRY_KEY) or 0)
        reg_ttl = int(connection.ttl(WORKER_REGISTRY_KEY) or -2)
        if active_count > 0 and reg_ttl > 0:
            return {"active": True, "active_workers": active_count, "ttl": reg_ttl}
        legacy_ttl = int(connection.ttl(LEGACY_SINGLETON_KEY) or -2)
        if legacy_ttl > 0:
            return {"active": True, "active_workers": 1, "ttl": legacy_ttl}
        return {"active": False, "active_workers": 0, "ttl": None}

    ttl_val = int(connection.ttl(WORKER_REGISTRY_KEY) or -2)
    if ttl_val <= 0:
        ttl_val = int(connection.ttl(LEGACY_SINGLETON_KEY) or -2)
    return {
        "active": ttl_val > 0,
        "active_workers": 1 if ttl_val > 0 else 0,
        "ttl": ttl_val if ttl_val > 0 else None,
    }


def enqueue_scoring_run(job_id: int) -> str:
    """Enqueue an async hybrid_v2 scoring run on RQ, deduplicating active runs per job."""
    from app.services.scoring_runs import process_scoring_run

    queue = get_resume_queue()
    rq_job_id = f"scoring-job-{job_id}"
    existing = queue.fetch_job(rq_job_id)
    if existing is not None:
        if existing.get_status() in ACTIVE_RQ_STATUSES:
            return rq_job_id
        existing.delete()
    queue.enqueue(
        process_scoring_run,
        job_id,
        job_id=rq_job_id,
        job_timeout=settings.SCORING_JOB_TIMEOUT_SECONDS,
        result_ttl=3600,
        failure_ttl=3600,
        meta={"job_id": job_id},
        description=f"Score resumes for job {job_id}",
    )
    return rq_job_id


def fetch_scoring_task(task_id: str) -> Job | None:
    """Fetch an enqueued scoring task from RQ by task_id."""
    return get_resume_queue().fetch_job(task_id)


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


def fail_interrupted_resume_items(connection: Redis | None = None) -> int:
    """Mark interrupted processing rows failed while preserving work active on sibling workers."""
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

    if not item_ids:
        return 0

    active_started_job_ids: set[str] = set()
    if connection is not None:
        try:
            queue = get_resume_queue(connection)
            registry = getattr(queue, "started_job_registry", None)
            if registry is not None:
                if hasattr(registry, "cleanup"):
                    registry.cleanup()
                active_started_job_ids = set(registry.get_job_ids())
        except Exception:
            logger.warning(
                "Could not inspect RQ started_job_registry during startup recovery",
                exc_info=True,
            )

    failed_count = 0
    for item_id in item_ids:
        if f"resume-item-{item_id}" in active_started_job_ids:
            continue
        mark_item_failed(
            item_id,
            "Resume processing was interrupted. Upload the file again.",
        )
        failed_count += 1
    return failed_count
