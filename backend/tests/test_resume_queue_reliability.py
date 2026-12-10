from types import SimpleNamespace
import threading

from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import LockNotOwnedError

from app import worker
from app.config import settings
from app.services import resume_processing, resume_queue
from app.services.resume_processing import TIMEOUT_FAILURE, mark_item_failed, process_resume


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


def test_killed_callback_ignores_non_resume_jobs(monkeypatch):
    calls = []
    monkeypatch.setattr(
        resume_queue,
        "mark_item_failed",
        lambda item_id, reason: calls.append((item_id, reason)),
    )
    scoring_job = SimpleNamespace(
        id="scoring-job-42",
        func_name="app.services.scoring_runs.process_scoring_run",
        args=(42,),
    )
    resume_queue.resume_job_killed(scoring_job, 999, 1, None)
    assert calls == []

    # Minimal SimpleNamespace without id/func_name remains compatible
    resume_queue.resume_job_killed(SimpleNamespace(args=(42,)), 999, 1, None)
    assert [item_id for item_id, _ in calls] == [42]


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


def test_interrupted_recovery_returns_zero_when_started_registry_errors(monkeypatch):
    session = FakeSession([61, 62])
    failures = []

    class BrokenStartedRegistry:
        def cleanup(self):
            raise RedisConnectionError("redis temporarily unreachable")

        def get_job_ids(self):
            return []

    fake_queue = SimpleNamespace(started_job_registry=BrokenStartedRegistry())
    monkeypatch.setattr("app.database.SessionLocal", lambda: session)
    monkeypatch.setattr(resume_queue, "get_resume_queue", lambda _conn=None: fake_queue)
    monkeypatch.setattr(
        resume_queue,
        "mark_item_failed",
        lambda item_id, reason: failures.append((item_id, reason)),
    )

    interrupted = resume_queue.fail_interrupted_resume_items(connection=object())
    assert interrupted == 0
    assert failures == []


def test_worker_prioritizes_scoring_queue_and_clamps_heartbeat_interval(monkeypatch):
    captured = {}

    class FakeHeartbeatThread:
        def __init__(self, target=None, args=(), kwargs=None, daemon=None):
            captured["heartbeat_kwargs"] = dict(kwargs or {})

        def start(self):
            pass

        def join(self, timeout=None):
            pass

    class FakeSpawnWorker:
        def __init__(self, queues, connection=None, name=None, work_horse_killed_handler=None):
            captured["queues"] = queues
            captured["name"] = name

        def work(self, with_scheduler=False):
            captured["with_scheduler"] = with_scheduler

    fake_conn = SimpleNamespace(ping=lambda: True)
    monkeypatch.setattr(worker, "get_worker_redis_connection", lambda: fake_conn)
    monkeypatch.setattr(worker, "register_worker_heartbeat", lambda *_a, **_kw: 1)
    monkeypatch.setattr(worker, "unregister_worker_heartbeat", lambda *_a, **_kw: None)
    monkeypatch.setattr(worker, "fail_interrupted_resume_items", lambda **_kw: 0)
    monkeypatch.setattr(worker, "enqueue_pending_resume_items", lambda **_kw: 0)
    monkeypatch.setattr(worker, "get_scoring_queue", lambda _conn=None: "scoring-q")
    monkeypatch.setattr(worker, "get_resume_queue", lambda _conn=None: "resume-q")
    monkeypatch.setattr(worker, "SpawnWorker", FakeSpawnWorker)
    monkeypatch.setattr(worker.threading, "Thread", FakeHeartbeatThread)
    monkeypatch.setattr(settings, "RESUME_PROCESSING_TIMEOUT_SECONDS", 10)
    monkeypatch.setattr(settings, "RETENTION_SWEEP_INTERVAL_SECONDS", 0)

    worker.main()

    assert captured["queues"] == ["scoring-q", "resume-q"]
    assert captured["heartbeat_kwargs"]["ttl_seconds"] == 90
    assert captured["heartbeat_kwargs"]["interval_seconds"] == 30.0
    assert captured["with_scheduler"] is False


def test_process_resume_timeout_persists_timeout_reason_and_reraises(monkeypatch, tmp_path):
    from contextlib import contextmanager
    import pytest
    from rq.timeouts import JobTimeoutException

    storage_key = "10_aaaa1111bbbb2222cccc3333dddd4444.pdf"
    fake_file = tmp_path / storage_key
    fake_file.write_bytes(b"%PDF-1.4\n")

    item = SimpleNamespace(
        id=81,
        resume_id=181,
        status="queued",
        storage_key=storage_key,
        failure_reason=None,
    )
    resume = SimpleNamespace(
        id=181,
        status="queued",
        failure_reason=None,
        raw_text=None,
        parsed_data=None,
    )

    class StubQuery:
        def __init__(self, target):
            self.target = target

        def filter(self, *_args):
            return self

        def with_for_update(self):
            return self

        def first(self):
            return item if self.target == "item" else resume

    class StubSession:
        def __init__(self):
            self.expired = 0
            self.rollbacks = 0
            self.commits = 0
            self.closed = False

        def execute(self, _stmt):
            item.status = "processing"
            return SimpleNamespace(one_or_none=lambda: SimpleNamespace(storage_key=storage_key))

        def query(self, model):
            from app.models.models import Resume, ResumeBatchItem

            if model is ResumeBatchItem:
                return StubQuery("item")
            if model is Resume:
                return StubQuery("resume")
            raise AssertionError(model)

        def expire_all(self):
            self.expired += 1

        def rollback(self):
            self.rollbacks += 1

        def commit(self):
            self.commits += 1

        def close(self):
            self.closed = True

    session = StubSession()
    deleted_paths = []

    class StubStorage:
        @contextmanager
        def open_local_path(self, key):
            assert key == storage_key
            yield fake_file

        def delete(self, p):
            deleted_paths.append(p)

    monkeypatch.setattr(resume_processing, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(resume_processing, "SessionLocal", lambda: session)
    monkeypatch.setattr(resume_processing, "get_storage_backend", lambda _d: StubStorage())
    monkeypatch.setattr(
        "app.services.parser.extract_text",
        lambda _p: (_ for _ in ()).throw(JobTimeoutException("Task exceeded maximum timeout value (120s)")),
    )

    with pytest.raises(JobTimeoutException):
        process_resume(81, expected_storage_key=storage_key)

    assert item.status == "failed"
    assert item.failure_reason == TIMEOUT_FAILURE
    assert item.storage_key is None
    assert resume.status == "failed"
    assert resume.failure_reason == TIMEOUT_FAILURE
    assert session.expired >= 1
    assert session.closed is True
    assert deleted_paths == [tmp_path / storage_key]


def test_retry_attempt_ids_and_stale_callback_fencing(monkeypatch):
    # 1. Retry while Attempt 1 is still in RQ "started" uses a distinct attempt-scoped ID
    k1 = "91_11111111111111111111111111111111.pdf"
    k2 = "91_22222222222222222222222222222222.pdf"
    job1_id = resume_queue.resume_item_job_id(91, k1)
    job2_id = resume_queue.resume_item_job_id(91, k2)
    assert job1_id != job2_id

    queue = FakeQueue({job1_id: FakeQueueJob("started")})
    monkeypatch.setattr(resume_queue, "get_resume_queue", lambda _conn=None: queue)
    resume_queue.enqueue_resume_item(91, storage_key=k2)

    assert len(queue.enqueued) == 1
    fn, args, kwargs = queue.enqueued[0]
    assert fn is process_resume
    assert args == (91,)
    assert kwargs["job_id"] == job2_id
    assert kwargs["expected_storage_key"] == k2
    assert kwargs["meta"] == {"item_id": 91, "storage_key": k2}

    # 2. Delayed Attempt 1 failure callback must NOT clobber queued Attempt 2
    item = SimpleNamespace(id=91, resume_id=191, status="queued", storage_key=k2, failure_reason=None)
    resume = SimpleNamespace(id=191, status="queued", failure_reason=None)

    class StubQuery:
        def filter(self, *_args):
            return self

        def with_for_update(self):
            return self

        def first(self):
            return item

    class StubSession:
        def __init__(self):
            self.rolled_back = False
            self.committed = False
            self.closed = False

        def query(self, _model):
            return StubQuery()

        def rollback(self):
            self.rolled_back = True

        def commit(self):
            self.committed = True

        def close(self):
            self.closed = True

    sess = StubSession()
    removed = []
    monkeypatch.setattr(resume_processing, "SessionLocal", lambda: sess)
    monkeypatch.setattr(resume_processing, "_remove_file", lambda p, _id: removed.append(p))

    mark_item_failed(91, "Timeout on attempt 1", expected_storage_key=k1)
    assert item.status == "queued"
    assert item.storage_key == k2
    assert resume.status == "queued"
    assert sess.rolled_back is True
    assert sess.committed is False
    assert removed == [] or removed == [None]

    # 3. fail_interrupted_resume_items preserves sibling worker running attempt-scoped job ID
    k_active = "71_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.pdf"
    k_dead = "72_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb.pdf"

    class TupleSession(FakeSession):
        def query(self, *_cols):
            return SimpleNamespace(
                filter=lambda *_a: SimpleNamespace(
                    order_by=lambda *_b: SimpleNamespace(all=lambda: list(self.ids))
                )
            )

    rows_session = TupleSession([(71, k_active), (72, k_dead)])
    failures = []

    class FakeStartedRegistry:
        def cleanup(self):
            pass

        def get_job_ids(self):
            return [resume_queue.resume_item_job_id(71, k_active)]

    monkeypatch.setattr("app.database.SessionLocal", lambda: rows_session)
    monkeypatch.setattr(
        resume_queue,
        "get_resume_queue",
        lambda _conn=None: SimpleNamespace(started_job_registry=FakeStartedRegistry()),
    )
    monkeypatch.setattr(
        resume_queue,
        "mark_item_failed",
        lambda item_id, reason, **kw: failures.append((item_id, reason, kw)),
    )
    marked = resume_queue.fail_interrupted_resume_items(connection=object())
    assert marked == 1
    assert failures == [
        (
            72,
            "Resume processing was interrupted. Upload the file again.",
            {"expected_storage_key": k_dead},
        )
    ]

    # 4. _run_default_retention_sweep also calls enqueue_pending_resume_items best-effort
    sweeps = []
    monkeypatch.setattr(
        worker,
        "get_redis_connection",
        lambda: SimpleNamespace(lock=lambda *_a, **_kw: SimpleNamespace(acquire=lambda blocking=False: False)),
    )
    # Contended lock exits before sweep; verify non-contended path calls pending recovery
    monkeypatch.setattr(
        worker,
        "get_redis_connection",
        lambda: SimpleNamespace(
            lock=lambda *_a, **_kw: SimpleNamespace(
                acquire=lambda blocking=False: True,
                release=lambda: None,
            )
        ),
    )
    monkeypatch.setattr(worker, "SessionLocal", lambda: StubSession())
    monkeypatch.setattr(
        worker,
        "run_retention_sweep",
        lambda _db, _dir: {"resumes": 0, "batches": 0, "refresh_tokens": 0, "otp_challenges": 0, "files": 0},
    )
    monkeypatch.setattr(worker, "enqueue_pending_resume_items", lambda: sweeps.append("recovered") or 1)
    worker._run_default_retention_sweep()
    assert sweeps == ["recovered"]


def test_worker_heartbeat_redis_connection_uses_finite_socket_timeout_and_closes(monkeypatch):
    from redis.exceptions import TimeoutError as RedisTimeoutError

    captured = {}

    class FakeConn:
        def __init__(self, url, **kwargs):
            self.url = url
            self.kwargs = kwargs
            self.closed = False

        def ping(self):
            return True

        def close(self):
            self.closed = True

    connections_created: list[FakeConn] = []

    def fake_from_url(url: str, **kwargs):
        conn = FakeConn(url, **kwargs)
        connections_created.append(conn)
        return conn

    monkeypatch.setattr(resume_queue.Redis, "from_url", fake_from_url)
    hb_conn = resume_queue.get_worker_heartbeat_redis_connection()
    assert hb_conn.kwargs["socket_timeout"] == settings.RESUME_QUEUE_SOCKET_TIMEOUT_SECONDS
    assert hb_conn.kwargs["socket_timeout"] > 0
    assert hb_conn.kwargs["socket_connect_timeout"] == settings.RESUME_QUEUE_SOCKET_TIMEOUT_SECONDS

    # worker.main() registers and unregisters using dedicated heartbeat connection and closes it
    worker_conn = FakeConn(settings.RESUME_QUEUE_REDIS_URL, socket_timeout=None)
    hb_calls: list[tuple[str, object]] = []
    monkeypatch.setattr(worker, "get_worker_redis_connection", lambda: worker_conn)
    monkeypatch.setattr(worker, "get_worker_heartbeat_redis_connection", lambda: hb_conn)
    monkeypatch.setattr(
        worker,
        "register_worker_heartbeat",
        lambda conn, wid, _ttl: hb_calls.append(("reg", conn)) or 1,
    )
    monkeypatch.setattr(
        worker,
        "unregister_worker_heartbeat",
        lambda conn, wid: hb_calls.append(("unreg", conn)),
    )
    monkeypatch.setattr(worker, "fail_interrupted_resume_items", lambda **_kw: 0)
    monkeypatch.setattr(worker, "enqueue_pending_resume_items", lambda **_kw: 0)
    monkeypatch.setattr(worker, "get_scoring_queue", lambda _c=None: "sq")
    monkeypatch.setattr(worker, "get_resume_queue", lambda _c=None: "rq")
    monkeypatch.setattr(
        worker,
        "SpawnWorker",
        lambda *_a, **_kw: SimpleNamespace(work=lambda with_scheduler=False: captured.setdefault("ran", True)),
    )
    monkeypatch.setattr(worker.settings, "RETENTION_SWEEP_INTERVAL_SECONDS", 0)

    worker.main()
    assert captured["ran"] is True
    assert hb_calls[0][0] == "reg" and hb_calls[0][1] is hb_conn
    assert hb_calls[1][0] == "unreg" and hb_calls[1][1] is hb_conn
    assert hb_conn.closed is True

    # Heartbeat loop triggers graceful loss signal quickly if socket times out past expiry
    lost: list[bool] = []
    monkeypatch.setattr(
        worker,
        "register_worker_heartbeat",
        lambda *_a, **_kw: (_ for _ in ()).throw(RedisTimeoutError("half-open socket timed out")),
    )
    stop_event = threading.Event()
    worker._renew_worker_heartbeat_loop(
        hb_conn,
        "w-timeout",
        stop_event,
        ttl_seconds=0.05,
        interval_seconds=0.001,
        retry_delay_seconds=0.001,
        on_heartbeat_lost=lambda: lost.append(True),
    )
    assert lost == [True]
