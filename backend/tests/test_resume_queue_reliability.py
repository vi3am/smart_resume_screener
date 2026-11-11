from types import SimpleNamespace

from app.config import settings
from app.services import resume_queue
from app.services.resume_processing import process_resume


class FakeSession:
    def __init__(self, ids):
        self.ids = ids
        self.closed = False

    def query(self, _column):
        return FakeQuery(self.ids)

    def close(self):
        self.closed = True


class FakeQuery:
    def __init__(self, ids):
        self.ids = ids

    def filter(self, *_conditions):
        return self

    def order_by(self, *_columns):
        return self

    def all(self):
        return [(item_id,) for item_id in self.ids]


class FakeQueueJob:
    def __init__(self, status):
        self.status = status
        self.deleted = False

    def get_status(self):
        return self.status

    def delete(self):
        self.deleted = True


class FakeQueue:
    def __init__(self, jobs):
        self.jobs = jobs
        self.enqueued = []

    def fetch_job(self, job_id):
        return self.jobs.get(job_id)

    def enqueue(self, function, *args, **kwargs):
        self.enqueued.append((function, args, kwargs))


def test_pending_items_are_reconciled_without_duplicate_active_jobs(monkeypatch):
    session = FakeSession([11, 12, 13, 14])
    jobs = {
        "resume-item-11": FakeQueueJob("queued"),
        "resume-item-12": FakeQueueJob("started"),
        "resume-item-13": FakeQueueJob("failed"),
        "resume-item-14": None,
    }
    queue = FakeQueue(jobs)
    monkeypatch.setattr("app.database.SessionLocal", lambda: session)
    monkeypatch.setattr(resume_queue, "get_resume_queue", lambda: queue)

    recovered = resume_queue.enqueue_pending_resume_items()

    assert recovered == 2
    assert session.closed is True
    assert jobs["resume-item-13"].deleted is True
    assert [entry[2]["job_id"] for entry in queue.enqueued] == [
        "resume-item-13",
        "resume-item-14",
    ]
    assert all(entry[0] is process_resume for entry in queue.enqueued)
    assert all(entry[2]["on_failure"] is resume_queue.resume_job_failed for entry in queue.enqueued)


def test_interrupted_processing_items_are_marked_failed_on_worker_restart(monkeypatch):
    session = FakeSession([21, 22])
    failures = []
    monkeypatch.setattr("app.database.SessionLocal", lambda: session)
    monkeypatch.setattr(
        resume_queue,
        "mark_item_failed",
        lambda item_id, reason: failures.append((item_id, reason)),
    )

    interrupted = resume_queue.fail_interrupted_resume_items()

    assert interrupted == 2
    assert session.closed is True
    assert [item_id for item_id, _ in failures] == [21, 22]
    assert all("interrupted" in reason.lower() for _, reason in failures)


def test_enqueue_uses_stable_job_id_and_configured_timeout(monkeypatch):
    queue = FakeQueue({})
    monkeypatch.setattr(settings, "RESUME_PROCESSING_TIMEOUT_SECONDS", 37)
    monkeypatch.setattr(resume_queue, "get_resume_queue", lambda: queue)

    resume_queue.enqueue_resume_item(31)

    function, args, kwargs = queue.enqueued[0]
    assert function is process_resume
    assert args == (31,)
    assert kwargs["job_id"] == "resume-item-31"
    assert kwargs["job_timeout"] == 37
    assert kwargs["on_failure"] is resume_queue.resume_job_failed


def test_failure_callbacks_mark_only_batch_item_id(monkeypatch):
    calls = []
    monkeypatch.setattr(
        resume_queue,
        "mark_item_failed",
        lambda item_id, reason: calls.append((item_id, reason)),
    )
    fake_job = SimpleNamespace(args=(42,))

    resume_queue.resume_job_failed(fake_job, None, TimeoutError, TimeoutError(), None)
    resume_queue.resume_job_killed(fake_job, 999, 1, None)

    assert [item_id for item_id, _ in calls] == [42, 42]
    assert all("resume text" not in reason.lower() for _, reason in calls)
