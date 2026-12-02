"""Integration and API tests for async RQ scoring run offload and task polling."""
from types import SimpleNamespace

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

    store: dict[str, dict] = {}

    class FakeRqJob:
        def __init__(self, job_id_str: str, meta: dict):
            self.id = job_id_str
            self.meta = meta
            self.status = "queued"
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
        def fetch_job(self, rq_job_id: str):
            return store.get(rq_job_id)

        def enqueue(self, fn, *args, job_id: str, meta: dict, **_kwargs):
            rq_job = FakeRqJob(job_id, meta)
            rq_job._fn = fn
            rq_job._args = args
            store[job_id] = rq_job
            return rq_job

    fake_queue = FakeQueue()
    monkeypatch.setattr(resume_queue, "get_resume_queue", lambda _conn=None: fake_queue)

    # 1. Enqueue returns 202 Accepted and deduplicates while queued/started
    first = client.post(f"/jobs/{job_id}/scoring-runs/?background=true", headers=headers_a)
    assert first.status_code == 202, first.text
    payload = first.json()
    assert payload["task_id"] == f"scoring-job-{job_id}"
    assert payload["job_id"] == job_id
    assert payload["status"] == "queued"
    assert payload["run"] is None

    second = client.post(f"/jobs/{job_id}/scoring-runs/?background=true", headers=headers_a)
    assert second.status_code == 202
    assert second.json()["task_id"] == payload["task_id"]

    task_id = payload["task_id"]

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
    fake_queue.fetch_job(task_id).status = "started"
    processing = client.get(f"/jobs/{job_id}/scoring-runs/tasks/{task_id}", headers=headers_a)
    assert processing.status_code == 200
    assert processing.json()["status"] == "processing"
    assert processing.json()["run"] is None

    # 4. Run real worker entrypoint process_scoring_run and poll done state
    outcome = process_scoring_run(job_id)
    assert outcome["ok"] is True
    rq_job = fake_queue.fetch_job(task_id)
    rq_job.status = "finished"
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

    # 7. Enqueue error cleanly maps RedisError to 503
    from redis.exceptions import RedisError

    monkeypatch.setattr(
        scoring_router,
        "enqueue_scoring_run",
        lambda _jid: (_ for _ in ()).throw(RedisError("redis down")),
    )
    unavailable = client.post(f"/jobs/{job_id}/scoring-runs/?background=true", headers=headers_a)
    assert unavailable.status_code == 503
    assert isinstance(SimpleNamespace(), SimpleNamespace)
