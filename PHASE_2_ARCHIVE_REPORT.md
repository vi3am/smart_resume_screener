# Phase 2 — Job Archive Report

**Status:** Implemented and verified on the current working tree.  
**Branch / commit:** `extension/implementation-roadmap` / `fb2dd5e`  
**Test database:** `resume_screener_test` (loaded from private `backend/.env.test`; credentials omitted).

## Behavior and API contract

- `JobPosting.is_archived` is a non-null Boolean with database default `false`. New-job API responses and job-list responses include `is_archived`.
- `PATCH /jobs/{job_id}/archive` accepts `{"is_archived": true}` to archive and `false` to restore. It returns HTTP 200 with the updated `JobOut` representation.
- Owner, admin, and recruiter roles may change archive status. A viewer receives 403. A caller from a different organization receives 404 for the job. A missing job receives 404; no bearer token receives 401.
- `GET /jobs/` returns both active and archived jobs with the status field. The frontend separates the two views locally.
- Archiving is a soft status update: it does not delete jobs, resumes, scoring runs, or scoring results.
- The current UI leaves upload and scoring controls available for archived jobs, and the backend does not reject those operations based on `is_archived`. No README or acceptance criterion defines archiving as a close-out lock. This remains a product-policy ambiguity; this phase preserves the existing behavior and adds no upload/scoring restriction.

## Important implementation finding

The scoring freshness check compares a scoring run's creation time with `JobPosting.updated_at`. SQLAlchemy normally updates that timestamp on any job row update. Archiving would therefore make an unchanged scoring run appear stale. The archive handler now preserves `updated_at` while changing only archive state. This keeps archive state separate from job requirement changes and preserves the existing scoring result as current.

## Frontend integration review

Reviewed `DashboardPage.jsx`, `JobDetailPage.jsx`, `JobResultsPage.jsx`, and the shared API client.

- Dashboard requests `GET /jobs/`, shows separate Open and Archived tabs, marks row status, and calls the archive route with the inverse status.
- The dashboard disables the row action while its request is in flight, updates the row after success, and displays an error message if the request fails. The row moves out of the selected tab after archive/restore.
- Job detail shows OPEN/ARCHIVED status and the archive/restore action, with a saving label and disabled button while updating. It displays success and error feedback.
- Archived jobs remain navigable and keep resume upload and scoring controls available.
- Job creation, editing, job detail loading, and scoring routes were not changed in the frontend. The production build and lint passed.
- The frontend test command covers utility tests, not React page interactions; archive-specific rendering/click behavior was inspected in source and is not covered by an automated component test.

## Files changed during Phase 2

- `backend/app/routers/jobs.py` — preserve the scoring freshness timestamp during archive-state updates.
- `backend/tests/test_job_archive.py` — add focused API coverage for defaults, status/listing, unauthenticated access, invalid IDs, organization isolation, viewer denial, recruiter restore, and resume/scoring preservation.
- `PHASE_2_ARCHIVE_REPORT.md` — this report.

The following archive-related changes were already uncommitted before Phase 2 and were reviewed, not replaced: `backend/app/models/models.py`, `backend/app/schemas/job.py`, `backend/alembic/versions/b8d4e2c91a60_add_archived_status_to_jobs.py`, the archive assertions in `backend/tests/test_api_routes.py`, plus archive UI in `frontend/src/pages/DashboardPage.jsx` and `frontend/src/pages/JobDetailPage.jsx`. Other existing frontend and report changes were preserved.

## Tests and quality checks

All backend tests used the private URL from `backend/.env.test`, validated as PostgreSQL with database name `resume_screener_test`; `DEBUG=True` was set only for the test process.

| Command | Result |
|---|---|
| `python -m pytest -q tests/test_job_archive.py` | 2 passed, 0 failed; 5 deprecation warnings |
| `python -m pytest -q` | 145 passed, 0 failed, 0 skipped; 11 deprecation warnings |
| `npm test` | 5 passed, 0 failed |
| `npm run lint` | Passed |
| `npm run build` | Passed; Vite production bundle generated |
| `git diff --check` | Passed |

The focused API tests confirmed that the latest scoring run remains available after archiving, and that both its resume and scoring result rows remain present. The Phase 1 migration verification already confirmed migration `b8d4e2c91a60` upgrades, downgrades, re-upgrades, and preserves job rows on this test database.

Warnings are deprecations from Pydantic's class-based schema config and Starlette/httpx test-client behavior. No warning caused a test failure.

## Remaining issues

1. Decide whether archive should mean “hide from the active list only” or also prevent new uploads/scoring. Current behavior is the former; this phase deliberately did not impose a new restriction.
2. Add React component or browser-level archive interaction tests if the project later adopts a frontend component-testing setup.
3. The job list endpoint intentionally returns archived and unarchived jobs; clients that need filtering must inspect `is_archived`.

No commits were created. Phase 2 is complete; Phase 3 requires separate approval.
