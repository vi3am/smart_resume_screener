import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError

from app.config import settings
from app.services import parser
from app.services.resume_processing import process_resume
from app.services.scan_check import SCANNED_MESSAGE, ScannedPdfError
from main import app

client = TestClient(app)
PASSWORD = "Test-Pass-123!"
CV_TEXT = "Alex Example knows Python well and has experience building services. " * 3


def make_job():
    email = f"batch_{uuid.uuid4().hex}@example.com"
    token = client.post("/auth/register", json={"email": email, "password": PASSWORD}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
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
