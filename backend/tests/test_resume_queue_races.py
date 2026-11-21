from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Event
import uuid

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.models.models import Resume, ResumeBatch, ResumeBatchItem
from app.services import parser, resume_processing, resume_queue, resume_uploads
from app.services.resume_processing import process_resume
from main import app


client = TestClient(app)
PASSWORD = "Race-Test-Password-123!"
CV_TEXT = "Taylor Candidate has Python, PostgreSQL, and Docker experience. " * 3


def _register(email: str) -> dict[str, str]:
    from tests.org_helpers import provision_owner_organization

    resp = client.post("/auth/register", json={"email": email, "password": PASSWORD})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    org_id = provision_owner_organization(email)
    return {
        "Authorization": f"Bearer {token}",
        "X-Organization-ID": str(org_id),
    }


def _create_job(headers: dict[str, str], title: str = "Backend Engineer") -> dict:
    resp = client.post(
        "/jobs/",
        headers=headers,
        json={
            "title": title,
            "description": "Build reliable backend queues and APIs.",
            "required_skills": ["Python", "PostgreSQL"],
            "min_years_experience": 1,
            "min_education_level": "associate",
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _patch_env(monkeypatch, tmp_path: Path, extract=None):
    queued_ids: list[int] = []
    monkeypatch.setattr(resume_uploads, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(resume_processing, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(resume_uploads, "enqueue_resume_item", queued_ids.append)
    monkeypatch.setattr(resume_uploads, "reserve_resume_uploads", lambda *_: True)
    monkeypatch.setattr(parser, "extract_text", extract or (lambda _: CV_TEXT))
    monkeypatch.setattr(parser, "parse_resume", lambda _: {"name": "Taylor Candidate", "skills": ["Python"]})
    return queued_ids


def test_two_workers_claim_same_item_atomically(monkeypatch, tmp_path):
    extract_calls = 0

    def extract(_path: str) -> str:
        nonlocal extract_calls
        extract_calls += 1
        return CV_TEXT

    queued_ids = _patch_env(monkeypatch, tmp_path, extract=extract)
    headers = _register(f"race_claim_{uuid.uuid4().hex}@example.com")
    job = _create_job(headers)

    upload = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[("files", ("claim.pdf", b"%PDF-1.4\ncontent", "application/pdf"))],
    )
    assert upload.status_code == 202, upload.text
    item_id = queued_ids[0]

    barrier = Barrier(2)

    def run_worker(_):
        barrier.wait(timeout=10)
        process_resume(item_id)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(run_worker, range(2)))

    assert extract_calls == 1
    assert list(tmp_path.iterdir()) == []
    with SessionLocal() as db:
        item = db.get(ResumeBatchItem, item_id)
        assert item.status == "done"
        assert item.resume.status == "done"


def test_retry_while_processing_is_rejected_and_preserves_inflight_result(monkeypatch, tmp_path):
    entered = Event()
    release = Event()

    def slow_extract(_path: str) -> str:
        entered.set()
        assert release.wait(timeout=10)
        return CV_TEXT

    queued_ids = _patch_env(monkeypatch, tmp_path, extract=slow_extract)
    headers = _register(f"race_retry_proc_{uuid.uuid4().hex}@example.com")
    job = _create_job(headers)

    upload = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[("files", ("inflight.pdf", b"%PDF-1.4\nv1", "application/pdf"))],
    )
    assert upload.status_code == 202, upload.text
    batch_id = upload.json()["batch_id"]
    item_id = queued_ids[0]

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(process_resume, item_id)
        assert entered.wait(timeout=10)

        retry_resp = client.post(
            f"/jobs/{job['id']}/resumes/batches/{batch_id}/items/{item_id}/retry",
            headers=headers,
            files={"file": ("inflight.pdf", b"%PDF-1.4\nv2", "application/pdf")},
        )
        assert retry_resp.status_code == 409, retry_resp.text
        # Retry must not have written a second file to disk.
        assert len(list(tmp_path.iterdir())) == 1

        release.set()
        future.result(timeout=10)

    assert list(tmp_path.iterdir()) == []
    with SessionLocal() as db:
        item = db.get(ResumeBatchItem, item_id)
        assert item.status == "done"
        assert item.resume.status == "done"
        assert item.resume.raw_text == CV_TEXT


def test_delete_while_processing_prevents_worker_from_resurrecting_resume(monkeypatch, tmp_path):
    entered = Event()
    release = Event()

    def slow_extract(_path: str) -> str:
        entered.set()
        assert release.wait(timeout=10)
        return CV_TEXT

    queued_ids = _patch_env(monkeypatch, tmp_path, extract=slow_extract)
    headers = _register(f"race_del_proc_{uuid.uuid4().hex}@example.com")
    job = _create_job(headers)

    upload = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[("files", ("delete_me.pdf", b"%PDF-1.4\ncontent", "application/pdf"))],
    )
    assert upload.status_code == 202, upload.text
    resume_id = upload.json()["results"][0]["resume_id"]
    item_id = queued_ids[0]

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(process_resume, item_id)
        assert entered.wait(timeout=10)

        deleted = client.delete(f"/jobs/{job['id']}/resumes/{resume_id}", headers=headers)
        assert deleted.status_code == 200, deleted.text
        assert deleted.json() == {"deleted": True}

        release.set()
        future.result(timeout=10)

    assert list(tmp_path.iterdir()) == []
    with SessionLocal() as db:
        assert db.get(Resume, resume_id) is None
        item = db.get(ResumeBatchItem, item_id)
        assert item is not None
        assert item.resume_id is None
        assert item.status == "failed"
        assert "deleted while processing" in (item.failure_reason or "").lower()


def test_job_deletion_blocked_while_items_queued_or_processing(monkeypatch, tmp_path):
    _patch_env(monkeypatch, tmp_path)
    headers = _register(f"race_job_del_{uuid.uuid4().hex}@example.com")
    job = _create_job(headers)

    upload = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[("files", ("queued.pdf", b"%PDF-1.4\ncontent", "application/pdf"))],
    )
    assert upload.status_code == 202, upload.text
    resume_id = upload.json()["results"][0]["resume_id"]

    # Blocked while resume is attached (400).
    blocked_attached = client.delete(f"/jobs/{job['id']}", headers=headers)
    assert blocked_attached.status_code == 400

    # Delete the resume, then simulate an orphaned active processing batch item.
    assert client.delete(f"/jobs/{job['id']}/resumes/{resume_id}", headers=headers).status_code == 200
    with SessionLocal() as db:
        batch = ResumeBatch(id=str(uuid.uuid4()), job_id=job["id"])
        db.add(batch)
        db.flush()
        active_item = ResumeBatchItem(
            batch_id=batch.id,
            resume_id=None,
            filename="orphan.pdf",
            storage_key=None,
            status="processing",
        )
        db.add(active_item)
        db.commit()
        active_item_id = active_item.id

    blocked_active = client.delete(f"/jobs/{job['id']}", headers=headers)
    assert blocked_active.status_code == 409
    assert "processing" in blocked_active.json()["detail"].lower()

    # Once active batch item terminates, job deletion succeeds.
    with SessionLocal() as db:
        row = db.get(ResumeBatchItem, active_item_id)
        row.status = "failed"
        db.commit()

    deleted_job = client.delete(f"/jobs/{job['id']}", headers=headers)
    assert deleted_job.status_code == 200
    assert deleted_job.json() == {"deleted": True}


def test_worker_crash_recovery_and_stale_worker_cannot_overwrite_retry(monkeypatch, tmp_path):
    entered_v1 = Event()
    release_v1 = Event()

    def extract(path: str) -> str:
        raw = Path(path).read_bytes()
        if b"attempt_1" in raw:
            entered_v1.set()
            assert release_v1.wait(timeout=10)
            return "STALE RESULT FROM ATTEMPT 1"
        return "FRESH RESULT FROM ATTEMPT 2"

    queued_ids = _patch_env(monkeypatch, tmp_path, extract=extract)
    headers = _register(f"race_recovery_{uuid.uuid4().hex}@example.com")
    job = _create_job(headers)

    upload = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[("files", ("recover.pdf", b"%PDF-1.4\nattempt_1", "application/pdf"))],
    )
    assert upload.status_code == 202, upload.text
    batch_id = upload.json()["batch_id"]
    item_id = queued_ids[0]

    with ThreadPoolExecutor(max_workers=1) as pool:
        stale_worker = pool.submit(process_resume, item_id)
        assert entered_v1.wait(timeout=10)

        # Simulate worker crash/restart recovery marking processing item failed.
        interrupted = resume_queue.fail_interrupted_resume_items()
        assert interrupted >= 1

        # User retries with attempt_2 while stale worker #1 is still winding down.
        retried = client.post(
            f"/jobs/{job['id']}/resumes/batches/{batch_id}/items/{item_id}/retry",
            headers=headers,
            files={"file": ("recover.pdf", b"%PDF-1.4\nattempt_2", "application/pdf")},
        )
        assert retried.status_code == 200, retried.text
        assert retried.json()["results"][0]["status"] == "queued"

        # Let stale worker #1 finish — it must NOT overwrite attempt_2 or delete attempt_2's file.
        release_v1.set()
        stale_worker.result(timeout=10)

    # Attempt 2's file must still be present and queued; worker #2 completes it cleanly.
    assert len(list(tmp_path.iterdir())) == 1
    with SessionLocal() as db:
        item = db.get(ResumeBatchItem, item_id)
        assert item.status == "queued"

    process_resume(item_id)
    assert list(tmp_path.iterdir()) == []
    with SessionLocal() as db:
        item = db.get(ResumeBatchItem, item_id)
        assert item.status == "done"
        assert item.resume.status == "done"
        assert item.resume.raw_text == "FRESH RESULT FROM ATTEMPT 2"


def test_concurrent_retry_requests_serialize_without_orphaning_files(monkeypatch, tmp_path):
    queued_ids = _patch_env(
        monkeypatch,
        tmp_path,
        extract=lambda _: (_ for _ in ()).throw(ValueError("bad pdf")),
    )
    headers = _register(f"race_conc_retry_{uuid.uuid4().hex}@example.com")
    job = _create_job(headers)

    upload = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[("files", ("flaky.pdf", b"%PDF-1.4\nbad", "application/pdf"))],
    )
    assert upload.status_code == 202, upload.text
    batch_id = upload.json()["batch_id"]
    item_id = queued_ids[0]
    process_resume(item_id)
    queued_ids.clear()

    barrier = Barrier(2)

    def attempt_retry(idx: int) -> int:
        with TestClient(app) as local_client:
            barrier.wait(timeout=10)
            resp = local_client.post(
                f"/jobs/{job['id']}/resumes/batches/{batch_id}/items/{item_id}/retry",
                headers=headers,
                files={"file": ("flaky.pdf", f"%PDF-1.4\nretry_{idx}".encode(), "application/pdf")},
            )
            return resp.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(attempt_retry, range(2)))

    assert statuses == [200, 409]
    assert len(queued_ids) == 1
    assert len(list(tmp_path.iterdir())) == 1


def test_enqueue_resume_item_clears_stale_rq_job_and_skips_active(monkeypatch):
    class FakeJob:
        def __init__(self, status: str):
            self.status = status
            self.deleted = False

        def get_status(self):
            return self.status

        def delete(self):
            self.deleted = True

    class FakeQueue:
        def __init__(self, jobs: dict[str, FakeJob]):
            self.jobs = jobs
            self.enqueued: list[str] = []

        def fetch_job(self, job_id: str):
            return self.jobs.get(job_id)

        def enqueue(self, _fn, _item_id, *, job_id, **_kwargs):
            self.enqueued.append(job_id)

    failed_job = FakeJob("failed")
    started_job = FakeJob("started")
    queue = FakeQueue({"resume-item-10": failed_job, "resume-item-11": started_job})
    monkeypatch.setattr(resume_queue, "get_resume_queue", lambda: queue)

    resume_queue.enqueue_resume_item(10)
    resume_queue.enqueue_resume_item(11)

    assert failed_job.deleted is True
    assert started_job.deleted is False
    assert queue.enqueued == ["resume-item-10"]


def test_deleting_queued_resume_cleans_only_its_own_file(monkeypatch, tmp_path):
    queued_ids = _patch_env(monkeypatch, tmp_path)
    headers = _register(f"race_file_clean_{uuid.uuid4().hex}@example.com")
    job = _create_job(headers)

    upload = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[
            ("files", ("first.pdf", b"%PDF-1.4\nfirst", "application/pdf")),
            ("files", ("second.pdf", b"%PDF-1.4\nsecond", "application/pdf")),
        ],
    )
    assert upload.status_code == 202, upload.text
    results = upload.json()["results"]
    first_resume_id, second_resume_id = results[0]["resume_id"], results[1]["resume_id"]
    first_item_id, second_item_id = queued_ids[0], queued_ids[1]
    assert len(list(tmp_path.iterdir())) == 2

    deleted = client.delete(f"/jobs/{job['id']}/resumes/{first_resume_id}", headers=headers)
    assert deleted.status_code == 200
    assert len(list(tmp_path.iterdir())) == 1

    # Running worker on the deleted item is a clean no-op; second resume completes normally.
    process_resume(first_item_id)
    process_resume(second_item_id)
    assert list(tmp_path.iterdir()) == []
    with SessionLocal() as db:
        assert db.get(Resume, first_resume_id) is None
        second = db.get(Resume, second_resume_id)
        assert second is not None and second.status == "done"


def test_retry_and_delete_enforce_organization_isolation_and_roles(monkeypatch, tmp_path):
    queued_ids = _patch_env(
        monkeypatch,
        tmp_path,
        extract=lambda _: (_ for _ in ()).throw(ValueError("bad pdf")),
    )
    owner = _register(f"race_owner_{uuid.uuid4().hex}@example.com")
    other = _register(f"race_other_{uuid.uuid4().hex}@example.com")
    job = _create_job(owner)

    # Invite a viewer and a recruiter into owner's organization.
    org_id = owner["X-Organization-ID"]
    viewer_email = f"race_viewer_{uuid.uuid4().hex}@example.com"
    viewer_invite = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": viewer_email, "role": "viewer"},
        headers=owner,
    ).json()
    viewer = _register(viewer_email)
    assert client.post(
        "/organizations/invitations/accept",
        json={"token": viewer_invite["token"]},
        headers=viewer,
    ).status_code == 200
    viewer["X-Organization-ID"] = org_id

    recruiter_email = f"race_recruiter_{uuid.uuid4().hex}@example.com"
    recruiter_invite = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": recruiter_email, "role": "recruiter"},
        headers=owner,
    ).json()
    recruiter = _register(recruiter_email)
    assert client.post(
        "/organizations/invitations/accept",
        json={"token": recruiter_invite["token"]},
        headers=recruiter,
    ).status_code == 200
    recruiter["X-Organization-ID"] = org_id

    upload = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=owner,
        files=[("files", ("isolated.pdf", b"%PDF-1.4\nbad", "application/pdf"))],
    )
    assert upload.status_code == 202
    batch_id = upload.json()["batch_id"]
    resume_id = upload.json()["results"][0]["resume_id"]
    item_id = queued_ids[0]
    process_resume(item_id)

    # Cross-org caller gets 404 on retry, resume delete, and job delete.
    assert client.post(
        f"/jobs/{job['id']}/resumes/batches/{batch_id}/items/{item_id}/retry",
        headers=other,
        files={"file": ("isolated.pdf", b"%PDF-1.4\nnew", "application/pdf")},
    ).status_code == 404
    assert client.delete(f"/jobs/{job['id']}/resumes/{resume_id}", headers=other).status_code == 404
    assert client.delete(f"/jobs/{job['id']}", headers=other).status_code == 404

    # Viewer gets 403 on retry, resume delete, and job delete.
    assert client.post(
        f"/jobs/{job['id']}/resumes/batches/{batch_id}/items/{item_id}/retry",
        headers=viewer,
        files={"file": ("isolated.pdf", b"%PDF-1.4\nnew", "application/pdf")},
    ).status_code == 403
    assert client.delete(f"/jobs/{job['id']}/resumes/{resume_id}", headers=viewer).status_code == 403
    assert client.delete(f"/jobs/{job['id']}", headers=viewer).status_code == 403

    # Recruiter cannot delete job (403), even after deleting resume.
    assert client.delete(f"/jobs/{job['id']}/resumes/{resume_id}", headers=recruiter).status_code == 200
    assert client.delete(f"/jobs/{job['id']}", headers=recruiter).status_code == 403
