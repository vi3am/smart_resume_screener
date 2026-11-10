import logging
import threading

from rq.worker import SpawnWorker

from app.config import settings
from app.services.resume_queue import (
    enqueue_pending_resume_items,
    fail_interrupted_resume_items,
    get_redis_connection,
    get_resume_queue,
    resume_job_killed,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def main() -> None:
    connection = get_redis_connection()
    connection.ping()
    worker_lock = connection.lock(
        "resume-worker-singleton",
        timeout=settings.RESUME_PROCESSING_TIMEOUT_SECONDS + 30,
        blocking_timeout=0,
        thread_local=False,
    )
    if not worker_lock.acquire(blocking=False):
        raise RuntimeError("A resume worker is already running")

    stop_heartbeat = threading.Event()

    def renew_worker_lock() -> None:
        while not stop_heartbeat.wait(30):
            try:
                worker_lock.extend(
                    settings.RESUME_PROCESSING_TIMEOUT_SECONDS + 30,
                    replace_ttl=True,
                )
            except Exception:
                logger.exception("Could not renew the resume worker lock")
                return

    heartbeat = threading.Thread(target=renew_worker_lock, daemon=True)
    heartbeat.start()
    try:
        interrupted = fail_interrupted_resume_items()
        recovered = enqueue_pending_resume_items()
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
