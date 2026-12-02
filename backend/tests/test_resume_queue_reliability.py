from types import SimpleNamespace
import threading

from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import LockNotOwnedError

from app import worker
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


def test_redis_connection_reuses_shared_pool_and_resets_on_url_change(monkeypatch):
    resume_queue.reset_redis_pool()
    created_pools = []

    class FakePool:
        def __init__(self, url: str, **kwargs):
            self.url = url
            self.connection_kwargs = dict(kwargs)
            self.disconnected = False

        def disconnect(self):
            self.disconnected = True

    def fake_from_url(url: str, **kwargs):
        pool = FakePool(url, **kwargs)
        created_pools.append(pool)
        return pool

    monkeypatch.setattr(resume_queue.ConnectionPool, "from_url", fake_from_url)
    monkeypatch.setattr(settings, "RESUME_QUEUE_REDIS_URL", "redis://localhost:6379/1")
    try:
        conn_a = resume_queue.get_redis_connection()
        conn_b = resume_queue.get_redis_connection()
        assert conn_a.connection_pool is conn_b.connection_pool
        assert len(created_pools) == 1
        assert created_pools[0].connection_kwargs["socket_timeout"] == settings.RESUME_QUEUE_SOCKET_TIMEOUT_SECONDS
        assert created_pools[0].connection_kwargs["socket_connect_timeout"] == settings.RESUME_QUEUE_SOCKET_TIMEOUT_SECONDS

        monkeypatch.setattr(settings, "RESUME_QUEUE_REDIS_URL", "redis://localhost:6379/2")
        conn_c = resume_queue.get_redis_connection()
        assert conn_c.connection_pool is created_pools[1]
        assert created_pools[0].disconnected is True
    finally:
        resume_queue.reset_redis_pool()


def test_worker_redis_connection_keeps_blocking_read_timeout_disabled(monkeypatch):
    captured = {}

    def fake_redis_from_url(url: str, **kwargs):
        captured["url"] = url
        captured["kwargs"] = kwargs
        return SimpleNamespace(url=url, kwargs=kwargs)

    monkeypatch.setattr(resume_queue.Redis, "from_url", fake_redis_from_url)
    resume_queue.get_worker_redis_connection()
    assert captured["url"] == settings.RESUME_QUEUE_REDIS_URL
    assert captured["kwargs"]["socket_timeout"] is None
    assert (
        captured["kwargs"]["socket_connect_timeout"]
        == settings.RESUME_QUEUE_SOCKET_TIMEOUT_SECONDS
    )


def test_worker_lock_loop_retries_transient_errors_and_signals_on_loss():
    class FlakyLock:
        def __init__(self):
            self.calls = 0

        def extend(self, _ttl, replace_ttl=True):
            self.calls += 1
            if self.calls == 1:
                raise RedisConnectionError("transient drop")
            if self.calls == 2:
                stop_ok.set()
                return True
            raise LockNotOwnedError("lost")

    stop_ok = threading.Event()
    lost_events: list[str] = []
    worker._renew_worker_lock_loop(
        FlakyLock(),
        stop_ok,
        ttl_seconds=10.0,
        interval_seconds=0.001,
        retry_delay_seconds=0.001,
        on_lock_lost=lambda: lost_events.append("lost"),
    )
    assert lost_events == []

    class OwnedErrorLock:
        def extend(self, _ttl, replace_ttl=True):
            raise LockNotOwnedError("lost lock")

    stop_lost = threading.Event()
    worker._renew_worker_lock_loop(
        OwnedErrorLock(),
        stop_lost,
        ttl_seconds=10.0,
        interval_seconds=0.001,
        retry_delay_seconds=0.001,
        on_lock_lost=lambda: lost_events.append("owned"),
    )
    assert lost_events == ["owned"]

    class AlwaysDownLock:
        def extend(self, _ttl, replace_ttl=True):
            raise RedisConnectionError("redis down")

    stop_down = threading.Event()
    worker._renew_worker_lock_loop(
        AlwaysDownLock(),
        stop_down,
        ttl_seconds=0.01,
        interval_seconds=0.001,
        retry_delay_seconds=0.001,
        on_lock_lost=lambda: lost_events.append("expired"),
    )
    assert lost_events == ["owned", "expired"]


def test_periodic_retention_loop_survives_errors_and_stops_cleanly():
    stop_event = threading.Event()
    attempts = 0

    def flaky_sweep():
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("transient sweep error")
        stop_event.set()
        return {"resumes": 1, "batches": 0, "refresh_tokens": 2, "otp_challenges": 3, "files": 0}

    worker._periodic_retention_loop(
        stop_event,
        interval_seconds=0.001,
        sweep_fn=flaky_sweep,
    )
    assert attempts == 2


def test_worker_fleet_heartbeat_registry_and_multi_worker_recovery(monkeypatch):
    class FakeFleetRedis:
        def __init__(self):
            self.entries: dict[str, float] = {}
            self.key_ttl = -2

        def zremrangebyscore(self, _key, _min, max_score):
            self.entries = {k: score for k, score in self.entries.items() if score > float(max_score)}
            if not self.entries:
                self.key_ttl = -2

        def zadd(self, _key, mapping):
            self.entries.update(mapping)

        def expire(self, _key, ttl_int):
            if self.entries:
                self.key_ttl = ttl_int

        def zcard(self, _key):
            return len(self.entries)

        def ttl(self, key):
            return self.key_ttl if key == resume_queue.WORKER_REGISTRY_KEY else -2

        def zrem(self, _key, member):
            self.entries.pop(member, None)
            if not self.entries:
                self.key_ttl = -2

    conn = FakeFleetRedis()
    assert resume_queue.register_worker_heartbeat(conn, "worker-a", 150) == 1
    assert resume_queue.register_worker_heartbeat(conn, "worker-b", 150) == 2

    fleet = resume_queue.get_worker_fleet_status(conn)
    assert fleet == {"active": True, "active_workers": 2, "ttl": 150}

    resume_queue.unregister_worker_heartbeat(conn, "worker-a")
    assert resume_queue.get_worker_fleet_status(conn) == {"active": True, "active_workers": 1, "ttl": 150}

    resume_queue.unregister_worker_heartbeat(conn, "worker-b")
    assert resume_queue.get_worker_fleet_status(conn) == {"active": False, "active_workers": 0, "ttl": None}

    # Sibling worker actively running resume-item-51 must NOT be marked interrupted/failed.
    session = FakeSession([51, 52])
    failures = []

    class FakeStartedRegistry:
        def __init__(self):
            self.cleaned = False

        def cleanup(self):
            self.cleaned = True

        def get_job_ids(self):
            return ["resume-item-51"]

    fake_queue = SimpleNamespace(started_job_registry=FakeStartedRegistry())
    monkeypatch.setattr("app.database.SessionLocal", lambda: session)
    monkeypatch.setattr(resume_queue, "get_resume_queue", lambda _conn=None: fake_queue)
    monkeypatch.setattr(
        resume_queue,
        "mark_item_failed",
        lambda item_id, reason: failures.append((item_id, reason)),
    )

    interrupted = resume_queue.fail_interrupted_resume_items(connection=conn)
    assert fake_queue.started_job_registry.cleaned is True
    assert interrupted == 1
    assert [item_id for item_id, _ in failures] == [52]


def test_default_retention_sweep_skips_when_sibling_holds_leader_lock(monkeypatch):
    class ContendedLock:
        def acquire(self, blocking=False):
            assert blocking is False
            return False

        def release(self):
            raise AssertionError("release must not be called when lock was not acquired")

    fake_conn = SimpleNamespace(lock=lambda *_args, **_kwargs: ContendedLock())
    monkeypatch.setattr(worker, "get_redis_connection", lambda: fake_conn)
    monkeypatch.setattr(
        worker,
        "SessionLocal",
        lambda: (_ for _ in ()).throw(AssertionError("DB must not open when lock is held")),
    )

    counts = worker._run_default_retention_sweep()
    assert counts == {"resumes": 0, "batches": 0, "refresh_tokens": 0, "otp_challenges": 0, "files": 0}

