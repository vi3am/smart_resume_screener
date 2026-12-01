import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Lock

import pytest
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import event

from app.config import settings
from app.database import SessionLocal, engine
from app.models.models import Resume, ResumeBatchItem
from app.services import parser
from app.services.resume_processing import process_resume
from app.services.scan_check import SCANNED_MESSAGE, ScannedPdfError
from main import app
from tests.org_helpers import provision_owner_organization

client = TestClient(app)
PASSWORD = "Test-Pass-123!"
CV_TEXT = "Alex Example knows Python well and has experience building services. " * 3


@pytest.fixture(autouse=True)
def _isolate_upload_dir(monkeypatch, tmp_path):
    from app.routers import resumes as resume_routes
    from app.services import resume_processing, resume_uploads

    monkeypatch.setattr(resume_routes, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(resume_uploads, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(resume_processing, "UPLOAD_DIR", tmp_path)


def make_job():
    email = f"batch_{uuid.uuid4().hex}@example.com"
    token = client.post("/auth/register", json={"email": email, "password": PASSWORD}).json()["access_token"]
    org_id = provision_owner_organization(email)
    headers = {"Authorization": f"Bearer {token}", "X-Organization-ID": str(org_id)}
    job = client.post("/jobs/", headers=headers, json={
        "title": "Test Role", "description": "Test description for batch uploads.",
        "required_skills": ["python"], "min_years_experience": 0, "min_education_level": "high_school",
    }).json()
    return job, headers


def pdf(name, content=b"%PDF-1.4\nfake"):
    return ("files", (name, content, "application/pdf"))


def patch_queue_and_parser(monkeypatch, extract=None):
    item_ids = []
    from app.services import resume_uploads

    monkeypatch.setattr(resume_uploads, "enqueue_resume_item", item_ids.append)
    monkeypatch.setattr(resume_uploads, "reserve_resume_uploads", lambda *_: True)
    monkeypatch.setattr(parser, "extract_text", extract or (lambda _: CV_TEXT))
    monkeypatch.setattr(parser, "parse_resume", lambda _: {"name": "Alex Example"})
    return item_ids


def finish_queued(item_ids):
    for item_id in item_ids:
        process_resume(item_id)


def test_batch_accepts_configured_file_limit_and_reports_async_progress(monkeypatch):
    item_ids = patch_queue_and_parser(monkeypatch)
    job, headers = make_job()
    response = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[pdf(f"cv_{i}.pdf") for i in range(settings.RESUME_BATCH_MAX_FILES)],
    )
    assert response.status_code == 202, response.text
    queued = response.json()
    assert queued["status"] == "queued"
    assert queued["queued"] == settings.RESUME_BATCH_MAX_FILES
    assert queued["done"] == queued["failed"] == 0
    assert len(queued["results"]) == settings.RESUME_BATCH_MAX_FILES
    assert all(result["status"] == "queued" and result["resume_id"] for result in queued["results"])

    finish_queued(item_ids)
    progress = client.get(
        f"/jobs/{job['id']}/resumes/batches/{queued['batch_id']}",
        headers=headers,
    )
    assert progress.status_code == 200
    completed = progress.json()
    assert completed["status"] == "done"
    assert completed["done"] == settings.RESUME_BATCH_MAX_FILES
    assert completed["queued"] == completed["processing"] == completed["failed"] == 0


def test_batch_rejects_more_than_configured_file_limit(monkeypatch):
    patch_queue_and_parser(monkeypatch)
    job, headers = make_job()
    file_limit = settings.RESUME_BATCH_MAX_FILES
    response = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[pdf(f"cv_{i}.pdf") for i in range(file_limit + 1)],
    )
    assert response.status_code == 400
    assert f"at most {file_limit}" in response.json()["detail"]


def test_batch_accepts_the_100_file_target(monkeypatch):
    item_ids = patch_queue_and_parser(monkeypatch)
    monkeypatch.setattr(settings, "RESUME_BATCH_MAX_FILES", 100)
    monkeypatch.setattr(settings, "RESUME_BATCH_MAX_BYTES", 100 * 1024 * 1024)
    job, headers = make_job()
    response = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[pdf(f"cv_{i}.pdf") for i in range(100)],
    )
    assert response.status_code == 202, response.text
    assert response.json()["total"] == 100
    assert len(item_ids) == 100
    finish_queued(item_ids)
    progress = client.get(
        f"/jobs/{job['id']}/resumes/batches/{response.json()['batch_id']}",
        headers=headers,
    )
    assert progress.status_code == 200
    assert progress.json()["done"] == 100
    assert progress.json()["failed"] == 0


def test_batch_rate_limit_failure_is_persisted_per_file(monkeypatch):
    patch_queue_and_parser(monkeypatch)
    from app.services import resume_uploads

    monkeypatch.setattr(resume_uploads, "reserve_resume_uploads", lambda *_: False)
    job, headers = make_job()
    response = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[pdf("rate_limited.pdf")],
    )
    assert response.status_code == 202, response.text
    result = response.json()["results"][0]
    assert result["status"] == "failed"
    assert "rate limit" in result["failure_reason"].lower()


def test_failed_batch_item_can_be_retried(monkeypatch):
    def extract(path):
        if b"scanned" in Path(path).read_bytes():
            raise ScannedPdfError(SCANNED_MESSAGE)
        return CV_TEXT

    item_ids = patch_queue_and_parser(monkeypatch, extract=extract)
    job, headers = make_job()
    initial = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[pdf("retry.pdf", b"%PDF-1.4\nscanned")],
    )
    assert initial.status_code == 202, initial.text
    item = initial.json()["results"][0]
    history = client.get(
        f"/jobs/{job['id']}/resumes/batches",
        headers=headers,
    )
    assert history.status_code == 200
    assert history.json()[0]["batch_id"] == initial.json()["batch_id"]
    process_resume(item_ids[0])

    retried = client.post(
        f"/jobs/{job['id']}/resumes/batches/{initial.json()['batch_id']}"
        f"/items/{item['item_id']}/retry",
        headers=headers,
        files={"file": ("retry.pdf", b"%PDF-1.4\nreadable", "application/pdf")},
    )
    assert retried.status_code == 200, retried.text
    assert retried.json()["queued"] == 1
    assert retried.json()["results"][0]["status"] == "queued"

    process_resume(item_ids[1])
    completed = client.get(
        f"/jobs/{job['id']}/resumes/batches/{initial.json()['batch_id']}",
        headers=headers,
    )
    assert completed.status_code == 200
    assert completed.json()["done"] == 1
    assert completed.json()["failed"] == 0


def test_batch_rejects_total_payload_over_limit(monkeypatch):
    patch_queue_and_parser(monkeypatch)
    monkeypatch.setattr(settings, "RESUME_BATCH_MAX_BYTES", 10)
    job, headers = make_job()
    response = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[pdf("a.pdf", b"%PDF-1.4\n1234"), pdf("b.pdf", b"%PDF-1.4\n5678")],
    )
    assert response.status_code == 413
    assert "total file payload" in response.json()["detail"]


def test_batch_rejects_no_files():
    job, headers = make_job()
    response = client.post(f"/jobs/{job['id']}/resumes/batch", headers=headers)
    assert response.status_code == 400


def test_scanned_resume_failure_does_not_stop_other_files(monkeypatch):
    def extract(path):
        if b"scanned" in Path(path).read_bytes():
            raise ScannedPdfError(SCANNED_MESSAGE)
        return CV_TEXT

    item_ids = patch_queue_and_parser(monkeypatch, extract=extract)
    job, headers = make_job()
    response = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[pdf("a.pdf"), pdf("scan.pdf", b"%PDF-1.4\nscanned"), pdf("c.pdf")],
    )
    assert response.status_code == 202, response.text
    batch = response.json()
    assert batch["queued"] == 3
    assert batch["failed"] == 0
    finish_queued(item_ids)

    progress = client.get(
        f"/jobs/{job['id']}/resumes/batches/{batch['batch_id']}",
        headers=headers,
    ).json()
    assert [item["status"] for item in progress["results"]] == ["done", "failed", "done"]
    assert progress["failed"] == 1
    assert "scanned" in progress["results"][1]["failure_reason"].lower()


def test_unsupported_file_fails_but_valid_files_are_queued(monkeypatch):
    item_ids = patch_queue_and_parser(monkeypatch)
    job, headers = make_job()
    response = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[pdf("a.pdf"), ("files", ("notes.txt", b"hello", "text/plain")), pdf("c.pdf")],
    )
    assert response.status_code == 202, response.text
    batch = response.json()
    assert [item["status"] for item in batch["results"]] == ["queued", "failed", "queued"]
    assert batch["results"][1]["failure_reason"]
    finish_queued(item_ids)


def test_batch_progress_is_owner_scoped(monkeypatch):
    patch_queue_and_parser(monkeypatch)
    job, headers = make_job()
    response = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[pdf("a.pdf")],
    )
    other_job, other_headers = make_job()
    denied = client.get(
        f"/jobs/{job['id']}/resumes/batches/{response.json()['batch_id']}",
        headers=other_headers,
    )
    assert denied.status_code == 404
    denied_retry = client.post(
        f"/jobs/{job['id']}/resumes/batches/{response.json()['batch_id']}"
        f"/items/{response.json()['results'][0]['item_id']}/retry",
        headers=other_headers,
        files={"file": ("a.pdf", b"%PDF-1.4\nreplacement", "application/pdf")},
    )
    assert denied_retry.status_code == 404
    missing = client.get(
        f"/jobs/{other_job['id']}/resumes/batches/{response.json()['batch_id']}",
        headers=headers,
    )
    assert missing.status_code == 404
    missing_history = client.get(
        f"/jobs/{other_job['id']}/resumes/batches",
        headers=headers,
    )
    assert missing_history.status_code == 404


def test_queue_outage_is_reported_as_per_file_failure(monkeypatch):
    def fail_enqueue(_item_id):
        raise RedisConnectionError("test Redis is unavailable")

    from app.services import resume_uploads

    monkeypatch.setattr(resume_uploads, "reserve_resume_uploads", lambda *_: True)
    monkeypatch.setattr(resume_uploads, "enqueue_resume_item", fail_enqueue)
    job, headers = make_job()
    response = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[pdf("a.pdf")],
    )
    assert response.status_code == 202, response.text
    result = response.json()["results"][0]
    assert result["status"] == "failed"
    assert "queue is unavailable" in result["failure_reason"].lower()


def test_redis_reservation_failure_is_reported_and_single_upload_returns_503(monkeypatch):
    item_ids = patch_queue_and_parser(monkeypatch)
    from app.services import resume_uploads

    def fail_reservation(*_args):
        raise RedisConnectionError("test Redis is unavailable")

    monkeypatch.setattr(resume_uploads, "reserve_resume_uploads", fail_reservation)
    job, headers = make_job()
    batch = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[pdf("redis_down.pdf")],
    )
    assert batch.status_code == 202, batch.text
    assert batch.json()["status"] == "failed"
    assert batch.json()["failed"] == 1
    assert item_ids == []

    single = client.post(
        f"/jobs/{job['id']}/resumes/",
        headers=headers,
        files={"file": ("single_redis_down.pdf", b"%PDF-1.4\nvalid", "application/pdf")},
    )
    assert single.status_code == 503, single.text


def test_pending_resume_limit_blocks_additional_uploads(monkeypatch):
    patch_queue_and_parser(monkeypatch)
    monkeypatch.setattr(settings, "RESUME_MAX_PENDING_PER_RECRUITER", 1)
    job, headers = make_job()
    first = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[pdf("first_pending.pdf")],
    )
    assert first.status_code == 202, first.text
    assert first.json()["queued"] == 1

    second = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[pdf("over_limit.pdf")],
    )
    assert second.status_code == 429, second.text
    with SessionLocal() as db:
        pending = db.query(Resume).join(ResumeBatchItem, ResumeBatchItem.resume_id == Resume.id).filter(
            Resume.job_id == job["id"], Resume.status == "queued"
        ).count()
    assert pending == 1


def test_duplicate_filenames_in_one_batch_fail_per_file_without_partial_500(monkeypatch):
    item_ids = patch_queue_and_parser(monkeypatch)
    job, headers = make_job()
    response = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[pdf("same_name.pdf"), pdf("same_name.pdf")],
    )
    assert response.status_code == 202, response.text
    assert [item["status"] for item in response.json()["results"]] == ["queued", "failed"]
    assert "same name" in response.json()["results"][1]["failure_reason"].lower()
    assert len(item_ids) == 1
    finish_queued(item_ids)


def test_processing_claim_prevents_concurrent_duplicate_execution(monkeypatch):
    item_ids = patch_queue_and_parser(monkeypatch)
    job, headers = make_job()
    response = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[pdf("concurrent.pdf")],
    )
    assert response.status_code == 202, response.text
    item_id = item_ids[0]
    select_barrier = Barrier(2)
    extract_lock = Lock()
    extract_calls = 0

    def synchronize_duplicate_claims(_conn, _cursor, statement, _params, _context, _many):
        if (
            statement.lstrip().upper().startswith("UPDATE RESUME_BATCH_ITEMS")
            and "RETURNING RESUME_BATCH_ITEMS.STORAGE_KEY" in statement.upper()
        ):
            select_barrier.wait(timeout=10)

    def extract_once(_path):
        nonlocal extract_calls
        with extract_lock:
            extract_calls += 1
        return CV_TEXT

    monkeypatch.setattr(parser, "extract_text", extract_once)
    event.listen(engine, "before_cursor_execute", synchronize_duplicate_claims)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(process_resume, item_id) for _ in range(2)]
            for future in futures:
                future.result(timeout=15)
    finally:
        event.remove(engine, "before_cursor_execute", synchronize_duplicate_claims)

    assert extract_calls == 1
    with SessionLocal() as db:
        item = db.query(ResumeBatchItem).filter(ResumeBatchItem.id == item_id).one()
        assert item.status == "done"
        assert item.resume.status == "done"


def test_processing_failure_cleans_temporary_file_and_updates_status(monkeypatch, tmp_path):
    item_ids = patch_queue_and_parser(monkeypatch)
    from app.services import resume_processing, resume_uploads

    monkeypatch.setattr(resume_uploads, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(resume_processing, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(parser, "extract_text", lambda _path: (_ for _ in ()).throw(ValueError("bad synthetic PDF")))
    job, headers = make_job()
    response = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[pdf("failure_cleanup.pdf")],
    )
    assert response.status_code == 202, response.text
    item_id = item_ids[0]
    assert list(tmp_path.iterdir())

    process_resume(item_id)

    assert list(tmp_path.iterdir()) == []
    with SessionLocal() as db:
        item = db.query(ResumeBatchItem).filter(ResumeBatchItem.id == item_id).one()
        assert item.status == "failed"
        assert item.resume.status == "failed"
        assert item.storage_key is None


def test_final_database_commit_failure_rolls_back_and_marks_item_failed(monkeypatch, tmp_path):
    from sqlalchemy import event as orm_event
    from app.services import resume_processing, resume_uploads

    item_ids = patch_queue_and_parser(monkeypatch)
    monkeypatch.setattr(resume_uploads, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(resume_processing, "UPLOAD_DIR", tmp_path)
    job, headers = make_job()
    response = client.post(
        f"/jobs/{job['id']}/resumes/batch",
        headers=headers,
        files=[pdf("transaction_failure.pdf")],
    )
    assert response.status_code == 202, response.text
    item_id = item_ids[0]
    commit_count = 0

    def fail_second_commit(_session):
        nonlocal commit_count
        commit_count += 1
        if commit_count == 2:
            raise RuntimeError("synthetic transaction failure")

    orm_event.listen(SessionLocal.class_, "before_commit", fail_second_commit)
    try:
        process_resume(item_id)
    finally:
        orm_event.remove(SessionLocal.class_, "before_commit", fail_second_commit)

    assert commit_count == 3
    assert list(tmp_path.iterdir()) == []
    with SessionLocal() as db:
        item = db.query(ResumeBatchItem).filter(ResumeBatchItem.id == item_id).one()
        assert item.status == "failed"
        assert item.resume.status == "failed"
        assert item.resume.raw_text is None
        assert item.resume.parsed_data is None
