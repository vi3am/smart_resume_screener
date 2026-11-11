# Backend Audit

**Audit date:** 2026-11-11  
**Branch / commit:** `extension/implementation-roadmap` / `fb2dd5e`  
**Scope:** Current working tree, including the documented extension work and the uncommitted changes present during this audit. This is a source and test audit, not a production database or deployment inspection.

## Status key

- **Implemented and verified:** source exists and a relevant test or recorded verification supports it.
- **Implemented, not verified here:** source exists, but this audit could not execute a relevant check.
- **Partially implemented:** some expected behavior exists, with a stated gap or limitation.
- **Not implemented:** no implementation was found in the inspected backend.
- **Recommended improvement:** proposed work, not an existing feature or verified defect.

## 1. Current architecture

The backend is a synchronous FastAPI application using SQLAlchemy ORM and PostgreSQL. `backend/main.py` assembles routers and provides a database-backed `/` health check. Pydantic schemas validate requests and serialize responses. Alembic owns schema migrations. Authentication uses bcrypt password hashing, signed JWT access tokens, and rotating opaque refresh tokens stored by SHA-256 hash. Organization membership and role dependencies scope jobs and their data.

Resume intake is handled by FastAPI multipart routes. The API validates and stages PDF/DOCX files under `backend/app/uploads`, persists batch state in PostgreSQL, then queues item IDs through Redis/RQ. A separate worker parses each item, writes extracted text and fields to PostgreSQL, and removes the temporary original. OCR support is optional and disabled by default. Scoring runs in the API process; the hybrid scorer uses skill rules plus a local Sentence-Transformers model. Evaluation tooling and a synthetic-looking small labelled dataset live under `backend/eval`.

The React frontend is outside this backend audit except where its API usage is described in the README. No cloud deployment or shared durable file storage is implemented. `backend/app/database.py` creates the SQLAlchemy engine at import time from `DATABASE_URL`.

## 2. API endpoint inventory

All application routes found in the router modules are listed below. `READ` means owner/admin/recruiter/viewer; `WRITE` means owner/admin/recruiter; `OWNER/ADMIN` and `OWNER/ADMIN for deletion` indicate the narrower role sets. Protected routes also require a valid bearer access token unless noted.

| Method and path | Purpose / access |
|---|---|
| `GET /` | Database connectivity status; unauthenticated. |
| `POST /auth/register` | Register account and create personal organization/owner membership; public. |
| `POST /auth/login` | Authenticate; returns access token and sets HTTP-only refresh cookie; public. |
| `POST /auth/refresh` | Rotate refresh token from cookie; public to caller with valid cookie. |
| `POST /auth/logout` | Revoke refresh-token family and clear cookie; public/idempotent. |
| `GET /organizations/` | List caller's memberships. |
| `POST /organizations/` | Create organization; caller becomes owner. |
| `GET /organizations/{organization_id}/members` | List members; organization member. |
| `POST /organizations/{organization_id}/invitations` | Invite member; owner/admin, with admin unable to grant admin. Returns one-time token; no email delivery. |
| `GET /organizations/{organization_id}/invitations` | List active invitations; owner/admin. |
| `DELETE /organizations/{organization_id}/invitations/{invitation_id}` | Revoke invitation; owner/admin. |
| `POST /organizations/invitations/accept` | Accept invitation for matching signed-in email. |
| `PATCH /organizations/{organization_id}/members/{membership_id}` | Change role; owner/admin subject to owner/admin restrictions. |
| `DELETE /organizations/{organization_id}/members/{membership_id}` | Remove member; owner/admin subject to owner/admin restrictions. |
| `POST /jobs/` | Create job in selected organization; WRITE. |
| `GET /jobs/` | List jobs in selected organization; READ. |
| `GET /jobs/{job_id}` | Read organization-scoped job; READ. |
| `PUT /jobs/{job_id}` | Replace editable job requirements; WRITE. |
| `PATCH /jobs/{job_id}/archive` | Archive/unarchive job; WRITE. **Present only in uncommitted working-tree edits at audit time; new migration also uncommitted.** |
| `DELETE /jobs/{job_id}` | Delete job if it has no attached resumes; owner/admin. |
| `POST /jobs/{job_id}/resumes/` | Submit one file through a one-item asynchronous batch; WRITE. |
| `DELETE /jobs/{job_id}/resumes/{resume_id}` | Delete resume and related scoring data; WRITE. |
| `GET /jobs/{job_id}/resumes/` | List resumes/status and parsed response data; READ. |
| `GET /jobs/{job_id}/resumes/{resume_id}/text` | Read extracted resume text after processing; READ. |
| `POST /jobs/{job_id}/resumes/{resume_id}/reparse` | Reparse stored resume text; WRITE. |
| `PUT /jobs/{job_id}/resumes/{resume_id}/skills` | Review/edit normalized skills; WRITE. |
| `GET /jobs/{job_id}/resumes/rankings` | Legacy semantic-only rankings; WRITE. Not used by current UI. |
| `POST /jobs/{job_id}/resumes/batch` | Submit asynchronous resume batch; WRITE. |
| `POST /jobs/{job_id}/resumes/batches/{batch_id}/items/{item_id}/retry` | Retry failed item with replacement file; WRITE. |
| `GET /jobs/{job_id}/resumes/batches` | List recent batch progress; READ. |
| `GET /jobs/{job_id}/resumes/batches/{batch_id}` | Read batch progress; READ. |
| `POST /jobs/{job_id}/scoring-runs/` | Score processed resumes and persist a hybrid run; WRITE. |
| `GET /jobs/{job_id}/scoring-runs/latest` | Read latest non-stale scoring run; READ. |

The authenticated organization selection is supplied using `X-Organization-ID`; when absent, the first membership is selected. There is no standalone OpenAPI route inventory file; FastAPI generates OpenAPI/Swagger from registered routes.

## 3. Database models and relationships

| Model/table | Purpose and relationships |
|---|---|
| `User` / `users` | Account and password hash. One-to-many refresh tokens and job postings; organization memberships connect through membership rows. |
| `RefreshToken` / `refresh_tokens` | Hashed refresh token, family/rotation metadata, expiry and revocation; belongs to user, cascade delete. |
| `Organization` / `organizations` | Tenant boundary and creator; one-to-many memberships, jobs through `organization_id`, invitations. |
| `OrganizationMembership` / `organization_memberships` | User-organization link with owner/admin/recruiter/viewer role; unique per organization/user and role check constraint. |
| `OrganizationInvitation` / `organization_invitations` | Hashed one-time invite token, role, email, expiry and acceptance state. |
| `JobPosting` / `job_postings` | Organization-owned job criteria and archive flag; belongs to recruiter and organization, has resumes. |
| `Resume` / `resumes` | Job-owned extracted text, parsed JSON text, state and timestamps; one legacy `MatchScore`; partial unique index prevents duplicate active filename per job. |
| `ResumeBatch` / `resume_batches` | Job-owned batch; cascades to batch items. |
| `ResumeBatchItem` / `resume_batch_items` | Per-file queue/progress/failure state, temporary storage key, optional resume link. |
| `MatchScore` / `match_scores` | Legacy single semantic score per resume; distinct from versioned scoring runs. |
| `ScoringRun` / `scoring_runs` | Job-level method, weights, run timestamp and resume count. |
| `ScoringResult` / `scoring_results` | Component scores and matched/missing skills per run/resume; unique pair and cascade from run/resume. |

Schema migrations cover the MVP tables and subsequent auth, organization, scoring freshness, async batch, and filename-index changes. The archive-status migration `b8d4e2c91a60` is present but untracked in the working tree and is not part of the audited commit. No live migration state was queried.

## 4. Services and business logic inventory

- `core/security.py`, `core/deps.py`: bcrypt password hashing, access JWT issue/validation.
- `core/organization_access.py`: selects membership and enforces organization role/job scoping.
- `services/resume_uploads.py`: filename/format validation, upload caps, temporary storage, batch rows, queue submission and retries.
- `services/resume_queue.py`, `worker.py`: Redis/RQ connection/enqueue/recovery callbacks and single-worker setup/lock behavior.
- `services/resume_processing.py`: process one queued file, persist parsed results/errors, and remove staged originals.
- `services/parser.py`: PDF/DOCX text extraction and heuristic candidate-field parsing; `services/fields.py` estimates experience and education.
- `services/skill_dictionary.py`: alias normalization and deterministic dictionary/labelled-section skill extraction.
- `services/scan_check.py`, `services/ocr.py`: scanned-PDF detection and bounded, opt-in English OCR.
- `services/scoring.py`: four component scorer, validation of weights, deterministic skill comparison, semantic similarity.
- `services/scoring_runs.py`: persist/read hybrid runs and breakdowns.
- `services/matcher.py`: legacy semantic-only scorer/model singleton.
- `services/resume_retention.py`, `app/cleanup_expired_resumes.py`: expire resume/batch records and stale local upload files; cleanup requires an external schedule.
- `services/file_utils.py`: safe display/storage filename helpers.
- `app/seed.py`: sample data seeding with database-name/password safeguards.
- `backend/eval`: labelled dataset loading, PII helpers, ranking metrics, evaluation/readiness checks, and tuning utilities.

## 5. Authentication and authorization review

**Implemented and verified in source/tests:** bcrypt password storage; generic failed-login response; JWT signature/expiry/type checks; refresh token hashes rather than raw tokens at rest; refresh rotation and family revocation on reuse; HTTP-only, SameSite strict cookie (Secure outside DEBUG); organization roles; object-level job scoping; invitation expiry, single-use state, and matching-email enforcement. Tests specifically cover auth rotation/tampering and organization role/isolation behavior.

**Partially implemented / operational limits:** registration is public and creates a new owner organization, with no invitation-only or administrator-controlled signup switch. Invitations return the secret token in the API response for manual sharing, and email delivery is not configured. Refresh-cookie CSRF protection relies on SameSite strict; deployment proxy/domain behavior is not audited. CORS allows only the hard-coded localhost Vite origin, so deployment configuration is not ready. There is no ownership transfer. Organization membership selection defaults to the first membership if the header is omitted, which is deterministic but can surprise multi-organization clients.

No cross-organization resume access was found in the route dependencies reviewed; resume text access is scoped through job lookup and job/resume IDs. The organization access tests cover isolation. This source review cannot establish deployed configuration or database-level tenant isolation.

## 6. Resume processing workflow

1. Authorized WRITE caller posts one file or a batch to a job-scoped route.
2. API validates extension, MIME/document structure, per-file size (5 MiB), file count (up to 100), aggregate payload (up to 100 MiB), per-organization intake and pending limits; stages under randomized storage key.
3. Batch and item status are stored in PostgreSQL; item IDs are enqueued through Redis/RQ in chunks capped at 10.
4. Worker processes one item at a time with a 120-second task timeout, extracts PDF/DOCX text, optionally OCRs scanned PDF only when explicitly enabled, then parses candidate details/skills/experience/education.
5. Extracted fields and raw text persist in PostgreSQL. Original temporary file is removed; per-item failure is reported without stopping the batch. Failed items may be retried with a replacement upload.

**Implemented and verified:** unit/API tests cover upload validation, batch bounds, per-file failure/retry/status, privacy deletion, parser behavior, and OCR boundaries. The baseline document records a local 100-synthetic-file Redis/RQ processing check, but it explicitly says this did not exercise the production `SpawnWorker` singleton-lock path.

**Partially implemented / limitations:** queue durability/recovery depends on external Redis operations and the worker being run; the API does not itself ensure a worker is available. The documented 120-second bound is task execution, not a full multipart request/body cap; deployment boundary must cap request size. Originals are local shared-filesystem files, so API/worker must share a host/storage. OCR is implemented but disabled by default and depends on local Tesseract. No distributed object storage or deployment topology is present.

## 7. AI matching and scoring workflow

The current scoring-run endpoint calls `score_cv()` for every processed resume, passing extracted/reviewed skills and parsed fields. It stores skill, experience, education, semantic and overall scores plus matched/missing skills. `METHOD = "hybrid_v1"`; default weights and normalization are in `services/scoring.py`. Latest-run retrieval detects changed job requirements, changed resume content/skills, or changed resume count and asks for a rerun. Semantic inference uses locally loaded `all-MiniLM-L6-v2`; embeddings are not persisted. A legacy `/rankings` endpoint runs semantic-only similarity and writes a legacy `MatchScore`.

**Implemented and verified:** tests cover required-skill aliases/whole terms, reviewed skills, experience/education, weighted formula, invalid weights, semantic ranking behavior and scoring-run API behavior. The evaluation harness compares random, skills, semantic, hybrid and ablation rankings with P@3/P@5/MRR.

**Limits:** no claim about candidate ability or bias reduction is supported. Repository documentation characterizes current evaluation as exploratory (3 postings, 20 profiles, 60 pairs, one held-out posting, no rationales, source/independence concerns). Semantic query/chunk inputs can exceed the model's 256 WordPiece token limit and be truncated. The legacy and hybrid endpoints have different formulas and persisted result models; clients should use scoring-runs for the hybrid breakdown. Scoring is synchronous in the API process and re-encodes inputs per run.

## 8. Test coverage and results

Backend tests cover API CRUD/auth, authorization and tenant isolation, privacy/deletion/retention, upload and batch state/retry, parser/field regressions, OCR, skills, scoring, configuration, migrations/environment safeguards, seed safety, and evaluation metrics/PII/readiness. The tests in `backend/tests/conftest.py` enforce PostgreSQL and reject database names not ending in `_test`.

**Executed during this audit:**

- `cd backend && ./.venv/bin/python -m pytest -q eval/tests` — **23 passed**.
- Backend suite — **not run**: `TEST_DATABASE_URL` was unset. No database URL was guessed or read from local secrets, so current working-tree backend behavior is not verified by a database test run.

**Previously recorded evidence:** `EXTENSION_BASELINE.md` says baseline commit `0b45c56` passed 109 backend tests, 21 eval tests, and frontend checks on 2026-11-10. That is historical baseline evidence and does not verify current branch changes. The active branch's archive edits and uncommitted migration are especially not verified by that baseline result.

## 9. Missing or incomplete functionality

- **Partially implemented:** deployment configuration for CORS, shared persistent upload storage, durable Redis, worker supervision, request-body caps, cleanup scheduling and backup-retention policy.
- **Partially implemented:** evaluation evidence; harness exists, but current dataset/readiness documentation says evidence is exploratory and insufficient for confirmatory performance claims.
- **Partially implemented:** OCR for scanned PDFs; code exists, intentionally off by default and host dependency required.
- **Not implemented:** candidate identity shared across jobs, email delivery, organization ownership transfer, cloud deployment, stored embeddings, and automated retention scheduling.
- **Not verified:** migration upgrade/downgrade on the current head and API/backend suite against a dedicated current test DB.
- **Working-tree-only feature:** job archive flag/API/migration are modifications made before this audit; their migration has not been shown applied or tested here.

## 10. Security and performance concerns

1. **Tenant privacy:** authorization is application-level; keep all resume/text/result access behind job scoping and retain regression tests for every new route. No DB row-level security was found.
2. **Sensitive data lifecycle:** raw resume text and parsed contact data remain in PostgreSQL up to retention/deletion. Cleanup is a manually scheduled command; backups need their own expiry policy. Avoid logging request bodies, resume text, or invite tokens.
3. **Upload resource bounds:** per-file and batch limits exist, but multipart overhead/request body must be capped at the server/proxy. DOCX archive expansion checks exist; arbitrary PDF parser CPU/memory behavior still warrants adversarial tests.
4. **Queue operations:** Redis persistence, availability monitoring, restart recovery, and production singleton-worker behavior need operational verification. Filesystem assumptions constrain horizontal scaling.
5. **Synchronous inference:** model initialization/download and scoring can consume substantial memory and block API workers. Existing local measurement is indicative only; concurrent and worst-case workloads were not measured.
6. **Input truncation:** semantic chunks are not token-count limited; long content is silently truncated at the model limit and can affect scores.
7. **Health behavior:** `/` catches a database exception and returns a degraded payload rather than an HTTP error status; monitoring must inspect the response body or this should be improved.
8. **Configuration:** CORS is hard-coded to localhost; `DEBUG` affects cookie security. Validate secure settings and HTTPS proxy behavior before any deployment.
9. **Legacy scoring route:** semantic-only `/rankings` is WRITE-protected and mutates legacy score rows on a GET request. It is not used by the UI, but its side effect and overlapping scoring contract should be considered for deprecation.
10. **Current uncommitted schema change:** archive API/model edit depends on an untracked Alembic migration; do not merge/run application code until migration review and upgrade/downgrade verification are complete.

These are review findings and operational risks; they are not all demonstrated exploitable vulnerabilities.

## 11. Baseline versus extension branch

`EXTENSION_BASELINE.md` identifies `0b45c56` as the known-good MVP commit. The current branch is `extension/implementation-roadmap`, currently at `fb2dd5e`, with extension commits after that baseline. The committed extension work adds organization membership/RBAC and invitation management; asynchronous Redis/RQ batches, progress and retry; upload and worker bounds; optional OCR; skill dictionary/review; scoring freshness; and expanded privacy/evaluation documentation and tests. Baseline documentation describes synchronous processing, 20 files per batch, no worker/time bound, and no organization membership model; current extension documentation describes up to 100 files, async processing and organization scope.

There are also uncommitted edits: backend archive status/API/schema/test and new Alembic migration; frontend UI edits and new design-system CSS. `backend/eval/results/dev_latest.json` is tracked as an earlier branch change according to baseline notes; this audit did not alter it. Nothing in the audit overwrote these files. Treat the working-tree changes as unreviewed extension work and keep them distinct from commit-level branch features.

## 12. Prioritized development roadmap

1. **Restore a reproducible verification environment:** configure a dedicated PostgreSQL database ending `_test`, run full backend suite and migration upgrade/downgrade, and record results for the exact current commit plus deliberate worktree changes.
2. **Review and finish current archive work:** inspect the migration against the model/schema/route, verify existing job responses and list behavior, then test upgrade/downgrade on the dedicated test database before committing.
3. **Reliability verification:** exercise Redis outage/restart, enqueue recovery, worker singleton locking and hard-timeout behavior; document worker supervision and request-body cap.
4. **Scoring verification:** confirm formula/weights and stale-run behavior against tests and evaluation harness; cap/tokenize semantic chunks or explicitly report truncation; keep legacy semantic endpoint's behavior clearly documented/deprecated if appropriate.
5. **Evaluation dataset quality:** follow the existing methodology to build a permissioned synthetic set with distinct profiles, held-out postings, blind human review, and evidence-based rationales before making ranking-performance claims.
6. **Privacy/security hardening:** verify lifecycle deletion including backups, check upload parser resource behavior, review auth-cookie/proxy/CORS settings, and test authorization on any new endpoint.
7. **Operational readiness and documentation:** implement only when deployment is in scope: durable shared storage, monitored Redis/worker, scheduled retention, request limits, secure CORS/HTTPS, and a deployment runbook.

The recruiter remains the final decision-maker; scores are screening aids and do not establish candidate ability or fairness.

## Audit boundary

This document records inspected source and available test evidence only. The database-backed backend suite, live PostgreSQL migration state, live Redis worker path, and deployed configuration were not inspected or verified in this audit. No application feature was implemented as part of the audit.
