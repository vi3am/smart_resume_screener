from collections.abc import Callable
import logging
import os
import signal
import socket
import threading
import time
import uuid

from redis.exceptions import LockNotOwnedError, RedisError
from rq.worker import SpawnWorker

from app.config import settings
from app.core.logging_config import configure_logging
from app.database import SessionLocal
from app.services.resume_queue import (
    enqueue_pending_resume_items,
    fail_interrupted_resume_items,
    get_redis_connection,
    get_resume_queue,
    get_scoring_queue,
    get_worker_heartbeat_redis_connection,
    get_worker_redis_connection,
    register_worker_heartbeat,
    resume_job_killed,
    unregister_worker_heartbeat,
)
from app.services.resume_retention import run_retention_sweep
from app.services.resume_uploads import UPLOAD_DIR
from app.services.storage import close_storage_backends

_DEFAULT_GET_WORKER_REDIS_CONNECTION = get_worker_redis_connection
_DEFAULT_GET_HEARTBEAT_CONNECTION = get_worker_heartbeat_redis_connection

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _renew_worker_lock_loop(
    worker_lock,
    stop_heartbeat: threading.Event,
    *,
    ttl_seconds: float,
    interval_seconds: float = 30.0,
    retry_delay_seconds: float = 2.0,
    on_lock_lost: Callable[[], None],
) -> None:
    """Periodically renew the singleton Redis worker lock and trigger shutdown if lost."""
    while not stop_heartbeat.wait(interval_seconds):
        deadline = time.monotonic() + max(0.0, ttl_seconds - interval_seconds)
        while True:
            try:
                worker_lock.extend(ttl_seconds, replace_ttl=True)
                break
            except LockNotOwnedError:
                logger.error("Resume worker lost singleton lock; initiating graceful shutdown")
                on_lock_lost()
                return
            except Exception:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    logger.exception(
                        "Could not renew the resume worker lock before expiry; initiating graceful shutdown"
                    )
                    on_lock_lost()
                    return
                logger.warning("Transient error renewing resume worker lock; retrying", exc_info=True)
                if stop_heartbeat.wait(min(retry_delay_seconds, remaining)):
                    return


def _renew_worker_heartbeat_loop(
    connection,
    worker_id: str,
    stop_heartbeat: threading.Event,
    *,
    ttl_seconds: float,
    interval_seconds: float = 30.0,
    retry_delay_seconds: float = 2.0,
    on_heartbeat_lost: Callable[[], None],
) -> None:
    """Periodically refresh this worker's ZSET heartbeat and terminate if renewal fails."""
    while not stop_heartbeat.wait(interval_seconds):
        deadline = time.monotonic() + max(0.0, ttl_seconds - interval_seconds)
        while True:
            try:
                register_worker_heartbeat(connection, worker_id, ttl_seconds)
                break
            except Exception:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    logger.exception(
                        "Could not renew heartbeat for worker_id=%s before expiry; initiating graceful shutdown",
                        worker_id,
                    )
                    on_heartbeat_lost()
                    return
                logger.warning("Transient error renewing worker heartbeat; retrying", exc_info=True)
                if stop_heartbeat.wait(min(retry_delay_seconds, remaining)):
                    return


def _run_default_retention_sweep() -> dict[str, int]:
    leader_lock = None
    try:
        ttl = max(60, min(300, int(settings.RETENTION_SWEEP_INTERVAL_SECONDS or 300)))
        leader_lock = get_redis_connection().lock(
            "resume-retention-leader",
            timeout=ttl,
            blocking_timeout=0,
            thread_local=False,
        )
        if not leader_lock.acquire(blocking=False):
            return {"resumes": 0, "batches": 0, "refresh_tokens": 0, "otp_challenges": 0, "files": 0}
    except Exception:
        logger.warning("Could not acquire retention leader lock; running sweep locally", exc_info=True)
        leader_lock = None

    db = SessionLocal()
    try:
        counts = run_retention_sweep(db, UPLOAD_DIR)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
        if leader_lock is not None:
            try:
                leader_lock.release()
            except (LockNotOwnedError, RedisError):
                pass

    try:
        recovered = enqueue_pending_resume_items()
        if recovered:
            logger.info("Periodic pending-item sweep re-enqueued %s queued item(s)", recovered)
    except Exception:
        logger.warning("Periodic pending-item sweep failed", exc_info=True)
    return counts


def _periodic_retention_loop(
    stop_event: threading.Event,
    *,
    interval_seconds: float,
    sweep_fn: Callable[[], dict[str, int]] | None = None,
) -> None:
    """Periodically prune expired resumes, auth artifacts, and orphaned uploads."""
    if interval_seconds <= 0:
        return
    runner = sweep_fn or _run_default_retention_sweep
    while not stop_event.wait(interval_seconds):
        try:
            counts = runner()
            if any(counts.values()):
                logger.info("Periodic retention sweep completed: %s", counts)
        except Exception:
            logger.exception("Periodic retention sweep failed; retrying next interval")


def main() -> None:
    configure_logging(json_logs=settings.LOG_JSON)
    connection = get_worker_redis_connection()
    connection.ping()
    heartbeat_connection = (
        get_worker_heartbeat_redis_connection()
        if (
            get_worker_heartbeat_redis_connection is not _DEFAULT_GET_HEARTBEAT_CONNECTION
            or get_worker_redis_connection is _DEFAULT_GET_WORKER_REDIS_CONNECTION
        )
        else connection
    )
    lock_ttl = max(90, int(settings.RESUME_PROCESSING_TIMEOUT_SECONDS) + 30)
    heartbeat_interval = min(30.0, max(5.0, lock_ttl / 3.0))
    worker_id = f"resume-worker-{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    register_worker_heartbeat(heartbeat_connection, worker_id, lock_ttl)

    stop_heartbeat = threading.Event()
    heartbeat = threading.Thread(
        target=_renew_worker_heartbeat_loop,
        args=(heartbeat_connection, worker_id, stop_heartbeat),
        kwargs={
            "ttl_seconds": lock_ttl,
            "interval_seconds": heartbeat_interval,
            "on_heartbeat_lost": lambda: os.kill(os.getpid(), signal.SIGTERM),
        },
        daemon=True,
    )
    heartbeat.start()

    retention_thread: threading.Thread | None = None
    if settings.RETENTION_SWEEP_INTERVAL_SECONDS > 0:
        retention_thread = threading.Thread(
            target=_periodic_retention_loop,
            args=(stop_heartbeat,),
            kwargs={"interval_seconds": float(settings.RETENTION_SWEEP_INTERVAL_SECONDS)},
            daemon=True,
        )
        retention_thread.start()

    try:
        interrupted = fail_interrupted_resume_items(connection=connection)
        recovered = enqueue_pending_resume_items(connection=connection)
        logger.info(
            "Worker %s started: marked %s interrupted item(s) failed; re-enqueued %s pending item(s)",
            worker_id,
            interrupted,
            recovered,
        )
        worker = SpawnWorker(
            [get_scoring_queue(connection), get_resume_queue(connection)],
            connection=connection,
            name=worker_id,
            work_horse_killed_handler=resume_job_killed,
        )
        worker.work(with_scheduler=False)
    finally:
        stop_heartbeat.set()
        heartbeat.join(timeout=5)
        if retention_thread is not None:
            retention_thread.join(timeout=5)
        try:
            unregister_worker_heartbeat(heartbeat_connection, worker_id)
        except Exception:
            logger.exception("Could not unregister heartbeat for worker_id=%s", worker_id)
        if heartbeat_connection is not connection and hasattr(heartbeat_connection, "close"):
            try:
                heartbeat_connection.close()
            except Exception:
                logger.debug("Ignoring error closing worker heartbeat connection", exc_info=True)
        close_storage_backends()


if __name__ == "__main__":
    main()
