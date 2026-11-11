# Phase 3 — Async Resume Processing Reliability Report

## Result

**Phase 3 is complete.** The source audit confirmed existing queue recovery, retry, upload limits, and temporary-file cleanup. I fixed two confirmed edge cases: concurrent duplicate processing and duplicate filenames inside one batch. No schema migration or queue framework change was needed.

## Existing architecture and lifecycle

1. The authenticated resume upload routes validate the job and organization, then call `resume_uploads` to check file count, aggregate and per-file size, document type, duplicate filename, pending-work limits, and Redis upload-rate capacity.
2. Uploads are saved under random storage keys in the private upload directory. Batch, item, and resume rows are committed in PostgreSQL in chunks of up to 10. The API enqueues each item in RQ with stable ID `resume-item-{item_id}`.
3. A worker process pings Redis, acquires a singleton Redis lock, and at startup marks items left in `processing` as failed and re-enqueues database items still `queued` when their RQ job is missing or terminal. Existing active RQ jobs are left alone.
4. `process_resume` claims a queued item, marks it and its resume `processing`, parses the stored file, and commits parsed data and `done` status. Parsing or database errors roll back and attempt to mark the item and resume `failed` with a generic failure reason.
5. Temporary originals are removed in the processor's `finally` block and by queue failure callbacks. Existing privacy tests cover cleanup after successful processing; Phase 3 adds failure cleanup coverage.

The normal state flow is `Uploaded → Queued → Processing → Completed/Failed` (`done` is the stored completed state). If Redis is unavailable during rate reservation, batch uploads return per-file failures and the single-upload route returns 503. If enqueue fails after rows and file are stored, the item is marked failed and its temporary file is removed. Retry is supported for failed items by uploading a replacement file.

## Audit findings and changes

- **Confirmed duplicate-processing race — fixed.** The old code read `queued` and then updated in separate steps, allowing two deliveries to both start. Processing now uses one conditional PostgreSQL `UPDATE … WHERE status = 'queued' RETURNING …` to claim the item. A two-thread test verifies extraction runs once.
- **Confirmed duplicate names within a batch — fixed.** Both uploads could pass the preflight database check and collide with the unique filename constraint partway through persistence. Preflight now detects repeated valid names in the same request and returns a per-file failure for later duplicates.
- **Failure callbacks and terminal states — tightened.** Failure callbacks lock the item row and leave already `done` or `failed` items unchanged.
- **Retry — existing behavior verified.** Existing API coverage retries a failed batch item with a replacement file, processes it, and checks the resulting status.
- **Batch counts and status — existing behavior verified.** Responses derive counts from item states; the pending-limit test checks that an extra upload is rejected without increasing queued work.
- **Database transaction failure — tested.** A simulated failure on the final processing commit rolls back parsed data, records a failed state, and removes the temporary file.
- **Queue limits — existing behavior verified.** Current defaults limit a batch to 100 files and 100 MiB total, each file to 5 MiB, uploads to 100 files per organization per rolling minute, and pending/processing resumes to 500 per organization. The API test lowers the pending limit to one and confirms the next request is rejected.
- **Redis and worker recovery — existing behavior tested at service-function level.** Tests verify Redis reservation errors, stable RQ IDs/timeouts, reconciliation of queued database items, skipping active jobs, and failure of items left processing at worker restart.

## Remaining risks and limits

- Recovery reconciliation runs when the worker starts. If Redis loses queued jobs while the worker remains alive, database rows can remain queued until the worker is restarted.
- A worker restart marks interrupted processing as failed; it does not resume parsing from a checkpoint. The user must retry with a replacement upload.
- Restart/recovery tests exercise the queue service functions with fakes; they do not launch a real Redis instance and `SpawnWorker` end to end.
- If the worker-lock heartbeat encounters a Redis error, it logs and stops renewing, while the worker loop continues. The lease can expire and another worker may start. The database claim prevents two workers from processing the same queued item, but worker lifecycle under Redis partition has not been integration-tested.
- A hard host/process failure can leave a temporary file until the existing age-based cleanup removes it. This cleanup requires its retention task to run.
- RQ enforces the configured 120-second job timeout (configurable). No hard CPU or memory limit per worker process was found. Deployment must enforce host/container resource limits if required.
- Database-unavailable errors can prevent failure-state persistence; in that case the row may remain queued or processing until database access returns and startup reconciliation runs.
- The duplicate filename check covers a single request. Concurrent separate upload requests can still race at the database uniqueness constraint; that race was outside the changes made in this phase.

## Verification

All test invocations loaded `backend/.env.test` without printing its values and validated that the target was exactly the PostgreSQL database `resume_screener_test` before running pytest. `DATABASE_URL` and `TEST_DATABASE_URL` were both set to this test-only URL for the test process.

| Command / check | Result |
|---|---|
| `./.venv/bin/python -m pytest -q tests/test_resume_batch.py tests/test_resume_queue_reliability.py` | **21 passed**, 5 warnings |
| `./.venv/bin/python -m pytest -q --tb=no` | **155 passed**, 11 warnings |
| `git diff --check` | Passed |

The first full-suite attempt was denied PostgreSQL network access by the sandbox; its database-backed tests could not connect. The same suite was rerun with database access after the test target was revalidated and passed. Warnings are existing Starlette/httpx and Pydantic deprecations, plus cookie API deprecation warnings.

No frontend files were changed, so frontend tests/build were not applicable. `backend/requirements-dev.txt` and backend configuration do not define a lint or type-check command, so no backend lint/type check was available to run.

## Operational requirements

- Keep the API and worker pointed at the same PostgreSQL database and Redis instance in each environment.
- Run and supervise at least one resume worker; the Redis lock intentionally prevents multiple normal worker instances.
- Restart the worker after Redis queue loss so startup reconciliation can compare RQ jobs against queued database rows.
- Keep the private upload directory writable by the API and worker and run the configured retention cleanup task.
- Treat failed/interrupted items as requiring user retry; monitor queue age, failed-item counts, worker heartbeat errors, Redis connectivity, and temporary upload storage.

## Files changed for Phase 3

- `backend/app/services/resume_processing.py` — atomic processing claim and serialized failure callback.
- `backend/app/services/resume_uploads.py` — same-batch duplicate filename handling.
- `backend/tests/test_resume_batch.py` — Redis outage, queue limit, duplicate-name, concurrent claim, cleanup, and transaction-failure tests.
- `backend/tests/test_resume_queue_reliability.py` — queue reconciliation, restart recovery, timeout/job ID, and failure callback tests.
- `PHASE_3_ASYNC_RELIABILITY_REPORT.md` — this report.

Earlier uncommitted Phase 1 and Phase 2 changes remain in the working tree and were preserved. No commit was created.
