from collections.abc import Callable
import logging
import os
import signal
import threading
import time

from redis.exceptions import LockNotOwnedError
from rq.worker import SpawnWorker

from app.config import settings
from app.services.resume_queue import (
    enqueue_pending_resume_items,
    fail_interrupted_resume_items,
    get_resume_queue,
    get_worker_redis_connection,
    resume_job_killed,
)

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


def main() -> None:
    connection = get_worker_redis_connection()
    connection.ping()
    lock_ttl = settings.RESUME_PROCESSING_TIMEOUT_SECONDS + 30
    worker_lock = connection.lock(
        "resume-worker-singleton",
        timeout=lock_ttl,
        blocking_timeout=0,
        thread_local=False,
    )
    if not worker_lock.acquire(blocking=False):
        raise RuntimeError("A resume worker is already running")

    stop_heartbeat = threading.Event()
    heartbeat = threading.Thread(
        target=_renew_worker_lock_loop,
        args=(worker_lock, stop_heartbeat),
        kwargs={
            "ttl_seconds": lock_ttl,
            "on_lock_lost": lambda: os.kill(os.getpid(), signal.SIGTERM),
        },
        daemon=True,
    )
    heartbeat.start()
    try:
        interrupted = fail_interrupted_resume_items()
        recovered = enqueue_pending_resume_items(connection=connection)
        logger.info(
            "Marked %s interrupted item(s) failed; re-enqueued %s pending item(s)",
            interrupted,
            recovered,
        )
        worker = SpawnWorker(
            [get_resume_queue(connection)],
            connection=connection,
            name="resume-worker",
            work_horse_killed_handler=resume_job_killed,
        )
        worker.work(with_scheduler=False)
    finally:
        stop_heartbeat.set()
        heartbeat.join(timeout=5)
        try:
            worker_lock.release()
        except Exception:
            logger.exception("Could not release the resume worker lock")


if __name__ == "__main__":
    main()
