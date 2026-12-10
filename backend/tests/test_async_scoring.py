"""Integration and API tests for async RQ scoring run offload and task polling."""

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.models.models import Resume
import app.routers.scoring as scoring_router
from app.services import resume_queue
from app.services.scoring_runs import process_scoring_run
from main import app
from tests.org_helpers import register_org_owner, unique_email

client = TestClient(app)


def _create_job_with_done_resume(headers: dict[str, str], title: str = "Backend Engineer") -> int:
    job_res = client.post(
        "/jobs/",
        json={
            "title": title,
            "description": "Build Python FastAPI REST APIs with PostgreSQL.",
            "required_skills": ["Python", "FastAPI", "PostgreSQL"],
            "min_years_experience": 1,
            "min_education_level": "bachelor",
        },
        headers=headers,
    )
    assert job_res.status_code == 200, job_res.text
    job_id = job_res.json()["id"]

    db = SessionLocal()
    try:
        db.add(
            Resume(
                job_id=job_id,
                filename="alice.pdf",
                status="done",
                raw_text=(
                    "Alice Candidate\n"
                    "EXPERIENCE\n"
                    "Backend Developer 2022 - 2025\n"
                    "- Built FastAPI services in Python with PostgreSQL.\n"
                    "SKILLS\n"
                    "Python, FastAPI, PostgreSQL\n"
                    "EDUCATION\n"
                    "Bachelor of Science in Computer Science\n"
                ),
                parsed_data='{"name": "Alice Candidate", "skills": ["Python", "FastAPI", "PostgreSQL"], "education_level": "bachelor"}',
            )
        )
        db.commit()
    finally:
        db.close()
    return job_id


def test_async_scoring_enqueue_dedup_isolation_and_worker_completion(monkeypatch):
    _, _, _, headers_a = register_org_owner(
        unique_email("async_a"),
        "Async Org A",
        test_client=client,
    )
    job_id = _create_job_with_done_resume(headers_a, title="Primary Async Role")
    other_job_res = client.post(
        "/jobs/",
        json={
            "title": "Sibling Role",
            "description": "Python role",
            "required_skills": ["Python"],
            "min_years_experience": 1,
            "min_education_level": "bachelor",
        },
        headers=headers_a,
    )
    assert other_job_res.status_code == 200
    other_job_id = other_job_res.json()["id"]

    _, _, _, headers_b = register_org_owner(
        unique_email("async_b"),
        "Async Org B",
        test_client=client,
    )

    from contextlib import nullcontext
    from redis.exceptions import RedisError
    from rq.job import JobStatus

    store: dict[str, dict] = {}

    class FakeRedisConn:
        def __init__(self):
            self.kv: dict[str, str] = {}

        def get(self, key: str):
            val = self.kv.get(key)
            return val.encode("utf-8") if val is not None else None

        def set(self, key: str, value: str, ex=None):
            self.kv[key] = value

        def lock(self, *_args, **_kwargs):
            return nullcontext()

    class FakeRqJob:
        def __init__(self, job_id_str: str, meta: dict):
            self.id = job_id_str
            self.meta = meta
            self.status = JobStatus.QUEUED
            self._result = None
            self.deleted = False

        def get_status(self):
            return self.status

        def return_value(self):
            return self._result

        def delete(self):
            self.deleted = True
            store.pop(self.id, None)

    class FakeQueue:
        def __init__(self):
            self.connection = FakeRedisConn()

        def fetch_job(self, rq_job_id: str):
            return store.get(rq_job_id)

        def enqueue(self, fn, *args, job_id: str, meta: dict, **_kwargs):
            rq_job = FakeRqJob(job_id, meta)
            rq_job._fn = fn
            rq_job._args = args
            store[job_id] = rq_job
            return rq_job

    fake_queue = FakeQueue()
    monkeypatch.setattr(resume_queue, "get_scoring_queue", lambda _conn=None: fake_queue)

    # 1. Enqueue returns 202 Accepted and deduplicates while queued/started
    first = client.post(f"/jobs/{job_id}/scoring-runs/?background=true", headers=headers_a)
    assert first.status_code == 202, first.text
    payload = first.json()
    assert payload["task_id"].startswith(f"scoring-job-{job_id}-")
    assert payload["job_id"] == job_id
    assert payload["status"] == "queued"
    assert payload["run"] is None

    second = client.post(f"/jobs/{job_id}/scoring-runs/?background=true", headers=headers_a)
    assert second.status_code == 202
    assert second.json()["task_id"] == payload["task_id"]

    # Differing custom weights while a run is active must return 409 Conflict
    conflicting = client.post(
        f"/jobs/{job_id}/scoring-runs/?background=true",
        json={"weights": {"skills": 0.55, "experience": 0.2, "education": 0.05, "semantic": 0.2}},
        headers=headers_a,
    )
    assert conflicting.status_code == 409

    task_id = payload["task_id"]

    # 1b. Queued polling with real RQ JobStatus.QUEUED enum returns status="queued"
    queued_poll = client.get(
        f"/jobs/{job_id}/scoring-runs/tasks/{payload['task_id']}",
        headers=headers_a,
    )
    assert queued_poll.status_code == 200
    assert queued_poll.json()["status"] == "queued"

    # 2. Cross-job and cross-org task access must return 404
    assert (
        client.get(f"/jobs/{other_job_id}/scoring-runs/tasks/{task_id}", headers=headers_a).status_code
        == 404
    )
    assert (
        client.get(f"/jobs/{job_id}/scoring-runs/tasks/{task_id}", headers=headers_b).status_code
        == 404
    )

    # 3. Processing state while RQ job is started
    fake_queue.fetch_job(task_id).status = JobStatus.STARTED
    processing = client.get(f"/jobs/{job_id}/scoring-runs/tasks/{task_id}", headers=headers_a)
    assert processing.status_code == 200
    assert processing.json()["status"] == "processing"
    assert processing.json()["run"] is None

    # 4. Run real worker entrypoint process_scoring_run and poll done state
    outcome = process_scoring_run(job_id)
    assert outcome["ok"] is True
    rq_job = fake_queue.fetch_job(task_id)
    rq_job.status = JobStatus.FINISHED
    rq_job._result = outcome

    completed = client.get(f"/jobs/{job_id}/scoring-runs/tasks/{task_id}", headers=headers_a)
    assert completed.status_code == 200, completed.text
    done_body = completed.json()
    assert done_body["status"] == "done"
    assert done_body["run"]["id"] == outcome["scoring_run_id"]
    assert done_body["run"]["results"][0]["filename"] == "alice.pdf"

    # 5. Structured worker failure returns status="failed" with safe detail
    rq_job._result = {"ok": False, "status_code": 503, "detail": "Model unavailable."}
    failed = client.get(f"/jobs/{job_id}/scoring-runs/tasks/{task_id}", headers=headers_a)
    assert failed.status_code == 200
    assert failed.json() == {
        "task_id": task_id,
        "job_id": job_id,
        "status": "failed",
        "detail": "Model unavailable.",
        "run": None,
    }

    # 6. Explicit background=false still runs synchronously and returns 201 Created
    sync_res = client.post(f"/jobs/{job_id}/scoring-runs/?background=false", headers=headers_a)
    assert sync_res.status_code == 201, sync_res.text
    assert sync_res.json()["results"][0]["filename"] == "alice.pdf"

    # 7. Independent per-run task IDs preserve finished run polling even after a second run starts
    custom_weights = {"skills": 0.55, "experience": 0.2, "education": 0.05, "semantic": 0.2}
    second_enqueue = client.post(
        f"/jobs/{job_id}/scoring-runs/?background=true",
        json={"weights": custom_weights},
        headers=headers_a,
    )
    assert second_enqueue.status_code == 202, second_enqueue.text
    task_id_2 = second_enqueue.json()["task_id"]
    assert task_id_2 != task_id
    assert task_id_2.startswith(f"scoring-job-{job_id}-")
    # Original task was never deleted and remains pollable while task_id_2 runs
    assert fake_queue.fetch_job(task_id).deleted is False
    rq_job._result = outcome
    preserved_poll = client.get(f"/jobs/{job_id}/scoring-runs/tasks/{task_id}", headers=headers_a)
    assert preserved_poll.status_code == 200
    assert preserved_poll.json()["status"] == "done"
    assert preserved_poll.json()["run"]["id"] == outcome["scoring_run_id"]

    # 8. Transient RedisError inside get_status() / return_value() returns 503 instead of 500
    def fail_status():
        raise RedisError("redis read timeout")

    monkeypatch.setattr(fake_queue.fetch_job(task_id_2), "get_status", fail_status)
    poll_err = client.get(f"/jobs/{job_id}/scoring-runs/tasks/{task_id_2}", headers=headers_a)
    assert poll_err.status_code == 503

    # 9. Enqueue error cleanly maps RedisError to 503
    monkeypatch.setattr(
        scoring_router,
        "enqueue_scoring_run",
        lambda _jid, weights=None: (_ for _ in ()).throw(RedisError("redis down")),
    )
    unavailable = client.post(f"/jobs/{job_id}/scoring-runs/?background=true", headers=headers_a)
    assert unavailable.status_code == 503


def test_async_scoring_bypass_blocked_unless_debug_or_disabled(monkeypatch):
    _, _, _, headers = register_org_owner(
        unique_email("bypass_guard"),
        "Bypass Guard Org",
        test_client=client,
    )
    job_id = _create_job_with_done_resume(headers, title="Bypass Guard Role")

    monkeypatch.setattr(scoring_router.settings, "SCORING_ASYNC_ENABLED", True)
    monkeypatch.setattr(scoring_router.settings, "DEBUG", False)
    blocked = client.post(f"/jobs/{job_id}/scoring-runs/?background=false", headers=headers)
    assert blocked.status_code == 400
    assert "disabled" in blocked.json()["detail"].lower()

    monkeypatch.setattr(scoring_router.settings, "DEBUG", True)
    debug_allowed = client.post(f"/jobs/{job_id}/scoring-runs/?background=false", headers=headers)
    assert debug_allowed.status_code == 201, debug_allowed.text


def test_scoring_releases_db_transaction_before_ml_inference(monkeypatch):
    from app.services import scoring_runs

    _, _, _, headers = register_org_owner(
        unique_email("tx_boundary"),
        "Tx Boundary Org",
        test_client=client,
    )
    job_id = _create_job_with_done_resume(headers, title="Transaction Boundary Role")

    tx_states_during_inference: list[bool] = []
    recorded_sessions = []
    orig_session_local = scoring_runs.__dict__.get("SessionLocal")

    # Instrument sync FastAPI get_db dependency and async process_scoring_run SessionLocal
    from app.database import get_db as real_get_db
    from main import app as fastapi_app

    def tracked_get_db():
        gen = real_get_db()
        db = next(gen)
        recorded_sessions.append(db)
        try:
            yield db
        finally:
            try:
                next(gen)
            except StopIteration:
                pass

    orig_build_batch_embedder = scoring_runs.build_batch_embedder
    orig_score_cv = scoring_runs.score_cv

    def spy_build_batch_embedder(job_query, cv_texts):
        assert recorded_sessions
        tx_states_during_inference.append(recorded_sessions[-1].in_transaction())
        return orig_build_batch_embedder(job_query, cv_texts)

    def spy_score_cv(*args, **kwargs):
        assert recorded_sessions
        tx_states_during_inference.append(recorded_sessions[-1].in_transaction())
        return orig_score_cv(*args, **kwargs)

    monkeypatch.setattr(scoring_runs, "build_batch_embedder", spy_build_batch_embedder)
    monkeypatch.setattr(scoring_runs, "score_cv", spy_score_cv)
    monkeypatch.setattr(scoring_runs, "_DEFAULT_SCORE_CV", spy_score_cv)
    monkeypatch.setattr(scoring_router.settings, "SCORING_ASYNC_ENABLED", False)

    prev_override = fastapi_app.dependency_overrides.get(real_get_db)
    fastapi_app.dependency_overrides[real_get_db] = tracked_get_db
    try:
        res = client.post(f"/jobs/{job_id}/scoring-runs/", headers=headers)
        assert res.status_code == 201, res.text
        assert tx_states_during_inference == [False, False]
    finally:
        if prev_override is None:
            fastapi_app.dependency_overrides.pop(real_get_db, None)
        else:
            fastapi_app.dependency_overrides[real_get_db] = prev_override

    # Also verify mid-inference resume deletion still triggers 409 ScoringConcurrencyError cleanly
    def delete_mid_inference(*args, **kwargs):
        killer_db = SessionLocal()
        try:
            killer_db.query(Resume).filter(Resume.job_id == job_id).delete()
            killer_db.commit()
        finally:
            killer_db.close()
        return orig_score_cv(*args, **kwargs)

    monkeypatch.setattr(scoring_runs, "score_cv", delete_mid_inference)
    monkeypatch.setattr(scoring_runs, "_DEFAULT_SCORE_CV", delete_mid_inference)
    outcome = process_scoring_run(job_id)
    assert outcome["ok"] is False
    assert outcome["status_code"] == 409
    assert orig_session_local is None


def test_staleness_checks_on_sync_post_and_task_get_and_parse_warnings_surfaced(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from rq.job import JobStatus
    from redis.exceptions import RedisError
    from app.models.models import JobPosting
    from app.services import scoring_runs

    _, _, _, headers = register_org_owner(
        unique_email("p1_stale_warn"),
        "P1 Stale Org",
        test_client=client,
    )
    job_res = client.post(
        "/jobs/",
        json={
            "title": "Backend Engineer",
            "description": "Build Python APIs.",
            "required_skills": ["Python", "PostgreSQL"],
            "min_years_experience": 1,
            "min_education_level": "bachelor",
        },
        headers=headers,
    )
    assert job_res.status_code == 200
    job_id = job_res.json()["id"]

    db = SessionLocal()
    try:
        db.add(
            Resume(
                job_id=job_id,
                filename="warn_cv.pdf",
                status="done",
                raw_text=(
                    "Dana Developer\n"
                    "EXPERIENCE\n"
                    "Engineer Jan 2024 - Present\n"
                    "- Python PostgreSQL APIs\n"
                ),
                parsed_data=(
                    '{"name": "Dana Developer", "skills": ["Python"], '
                    '"education_level": "bachelor", '
                    '"parse_warnings": ["Scanned header omitted; verify dates manually."]}'
                ),
            )
        )
        db.commit()
    finally:
        db.close()

    # 1. UTC consistency between create_run & run_out across non-UTC func.now() crossing midnight
    non_utc_ts = datetime(2026, 12, 10, 1, 15, tzinfo=timezone(timedelta(hours=7)))  # -> 2026-12-09 UTC
    monkeypatch.setattr(scoring_router.settings, "SCORING_ASYNC_ENABLED", False)

    # Intercept func.now() result returned during create_run while preserving real DB Session
    orig_create_run = scoring_runs.create_run
    captured_as_of: list = []
    orig_score_cv = scoring_runs.score_cv

    def spy_score_cv(*args, **kwargs):
        captured_as_of.append(kwargs.get("as_of"))
        return orig_score_cv(*args, **kwargs)

    monkeypatch.setattr(scoring_runs, "score_cv", spy_score_cv)
    monkeypatch.setattr(scoring_runs, "_DEFAULT_SCORE_CV", spy_score_cv)

    from sqlalchemy.sql.functions import now as sa_now_fn
    orig_normalize = scoring_runs._normalize_utc_timestamp

    def override_ts(ts):
        return orig_normalize(non_utc_ts)

    # Only verify create_run vs run_out agreement when snapshot_ts is non-UTC aware
    monkeypatch.setattr(scoring_runs, "_normalize_utc_timestamp", override_ts)
    sync_run_res = client.post(f"/jobs/{job_id}/scoring-runs/?background=false", headers=headers)
    assert sync_run_res.status_code == 201, sync_run_res.text
    sync_body = sync_run_res.json()
    assert captured_as_of[-1].isoformat() == "2026-12-09"
    assert sync_body["results"][0]["parse_warnings"] == ["Scanned header omitted; verify dates manually."]
    monkeypatch.setattr(scoring_runs, "_normalize_utc_timestamp", orig_normalize)

    # 2. Sync POST detects mid-inference job edit via staleness check on returned ScoringRunOut
    orig_build_batch_embedder = scoring_runs.build_batch_embedder

    def edit_job_during_inference(*args, **kwargs):
        edit_db = SessionLocal()
        try:
            job_row = edit_db.query(JobPosting).filter(JobPosting.id == job_id).one()
            job_row.updated_at = datetime.now(timezone.utc) + timedelta(minutes=5)
            edit_db.commit()
        finally:
            edit_db.close()
        return orig_build_batch_embedder(*args, **kwargs)

    monkeypatch.setattr(scoring_runs, "build_batch_embedder", edit_job_during_inference)
    stale_sync = client.post(f"/jobs/{job_id}/scoring-runs/?background=false", headers=headers)
    assert stale_sync.status_code == 201, stale_sync.text
    stale_sync_body = stale_sync.json()
    assert stale_sync_body["is_stale"] is True
    assert "changed" in stale_sync_body["stale_reason"].lower()
    monkeypatch.setattr(scoring_runs, "build_batch_embedder", orig_build_batch_embedder)

    # 3. GET /tasks/{task_id} applies compute_run_staleness when finished & propagates RedisError
    run_id = stale_sync_body["id"]

    class DoneRqJob:
        id = f"scoring-job-{job_id}-done"
        meta = {"job_id": job_id}

        def get_status(self):
            return JobStatus.FINISHED

        def return_value(self):
            return {"ok": True, "scoring_run_id": run_id, "job_id": job_id}

    monkeypatch.setattr(scoring_router, "fetch_scoring_task", lambda _tid: DoneRqJob())
    poll_stale = client.get(
        f"/jobs/{job_id}/scoring-runs/tasks/scoring-job-{job_id}-done",
        headers=headers,
    )
    assert poll_stale.status_code == 200, poll_stale.text
    poll_body = poll_stale.json()
    assert poll_body["status"] == "done"
    assert poll_body["run"]["id"] == run_id
    assert poll_body["run"]["is_stale"] is True
    assert "changed" in poll_body["run"]["stale_reason"].lower()
    assert poll_body["run"]["results"][0]["parse_warnings"] == [
        "Scanned header omitted; verify dates manually."
    ]

    # Clear future updated_at so fresh run & task GET report is_stale=False
    fix_db = SessionLocal()
    try:
        job_row = fix_db.query(JobPosting).filter(JobPosting.id == job_id).one()
        job_row.updated_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        fix_db.commit()
    finally:
        fix_db.close()

    fresh_sync = client.post(f"/jobs/{job_id}/scoring-runs/?background=false", headers=headers)
    assert fresh_sync.status_code == 201
    fresh_id = fresh_sync.json()["id"]
    assert fresh_sync.json()["is_stale"] is False

    class FreshDoneRqJob(DoneRqJob):
        def return_value(self):
            return {"ok": True, "scoring_run_id": fresh_id, "job_id": job_id}

    monkeypatch.setattr(scoring_router, "fetch_scoring_task", lambda _tid: FreshDoneRqJob())
    poll_fresh = client.get(
        f"/jobs/{job_id}/scoring-runs/tasks/scoring-job-{job_id}-done",
        headers=headers,
    )
    assert poll_fresh.status_code == 200
    assert poll_fresh.json()["run"]["is_stale"] is False

    # return_value() raising RedisError returns clean 503
    class ReturnValueFailsJob(DoneRqJob):
        def return_value(self):
            raise RedisError("redis read failure")

    monkeypatch.setattr(scoring_router, "fetch_scoring_task", lambda _tid: ReturnValueFailsJob())
    err_poll = client.get(
        f"/jobs/{job_id}/scoring-runs/tasks/scoring-job-{job_id}-done",
        headers=headers,
    )
    assert err_poll.status_code == 503
    assert "temporarily unavailable" in err_poll.json()["detail"].lower()

    # fetch_scoring_task() raising RedisError returns clean 503
    monkeypatch.setattr(
        scoring_router,
        "fetch_scoring_task",
        lambda _tid: (_ for _ in ()).throw(RedisError("redis socket down")),
    )
    fetch_err = client.get(
        f"/jobs/{job_id}/scoring-runs/tasks/scoring-job-{job_id}-done",
        headers=headers,
    )
    assert fetch_err.status_code == 503
    assert "redis://".lower() not in fetch_err.text.lower()
