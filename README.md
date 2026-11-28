# Smart Resume Screener

A full-stack app for creating job postings, uploading resumes, and matching candidates to a job description. The backend is FastAPI with PostgreSQL; the frontend is React and Vite.

## MVP workflow

- Create a job with its required skills, minimum experience, and education level.
- Upload PDF or DOCX resumes (up to 100 files per batch, 5 MiB per file, 100 MiB total; extraction runs asynchronously via Redis/RQ).
- Review extracted resume details, then run hybrid scoring to rank candidates and inspect each score component.
- Search results by candidate name, filename, or skill, or filter by minimum match score.
- Select candidates in the ranking table and export only the selected shortlist as CSV.

### Mandatory MVP vs. implemented extensions

| Area | Mandatory MVP (Project Plan baseline) | Implemented extensions in this branch |
|---|---|---|
| Access model | Single recruiter authentication & job isolation | Multi-organization workspaces with 4-tier RBAC (`owner`, `admin`, `recruiter`, `viewer`), 7-day single-use invite tokens, Google OAuth, passwordless Email OTP, optional Email 2FA (`/security`), role-tailored Bento dashboards, and split-screen Auth UI |
| Resume uploads | Text-based English PDF & DOCX (5-file plan baseline) | Asynchronous Redis/RQ batches up to 100 files / 100 MiB total with live polling and per-file retry |
| Scanned PDFs | Reject scanned/image-only PDFs (default `RESUME_OCR_ENABLED=False`) | Optional local Tesseract OCR (`RESUME_OCR_ENABLED=True`, capped at 5 pages and 15 s/page) |
| Job & skill review | Job CRUD + deterministic skill extraction & normalization | Non-destructive job archiving (`PATCH /jobs/{id}/archive`), recruiter skill editing (`PUT /resumes/{id}/skills`), and extracted-text viewer |

See [the resume privacy policy](./backend/PRIVACY.md), [evaluation methodology](./backend/eval/METHODOLOGY.md), and [review rubric](./backend/eval/data/synthetic_v1/RUBRIC.md) for verified behavior, security/retention controls, and evaluation governance.

## Resume parsing support

The required MVP accepts readable, text-based PDF and DOCX resumes in English.
Khmer and other languages are not supported. Scanned/image-only PDF OCR is an
optional extension beyond the required MVP scope; it is implemented in the
current worker but disabled by default. To enable it, set
`RESUME_OCR_ENABLED=True` in the worker environment, install Tesseract with
English language data on the worker, and restart the worker. When disabled,
scanned PDFs fail with a message to upload a text-based PDF or DOCX. When
enabled, OCR is limited to five pages and 15 seconds per page. Text-based PDF
and DOCX parsing do not require the Tesseract executable.

DOCX paragraphs and table cells are extracted. PDF text is extracted in the
order provided by the PDF text layer; tables, two-column layouts, decorative
icons, and unusual reading order can produce incomplete or rearranged text.
OCR may recognize printed words in scans, but does not interpret decorative
icons or guarantee correct column order. Review extracted details against the
original resume.

With OCR disabled, a scanned PDF fails with: “Scanned or image-only PDFs are
not supported unless optional OCR is enabled. Upload a text-based PDF or a
DOCX.” With OCR enabled, an unreadable scan fails with: “This scanned PDF did
not yield enough readable English text after OCR. Upload a clearer,
text-based PDF or a DOCX.” Empty DOCX files fail with: “No readable text was
found. Upload a readable PDF or DOCX file.” Other corrupt or unreadable files
receive a per-file message asking for a valid, readable PDF or DOCX. Missing
name or email does not fail a readable file: the candidate card shows “Name
not detected” or “Email not detected.” When no skills are extracted, it shows
“No skills detected”; required-skill scoring still checks the available
resume text, so unmentioned requirements appear as missing. Missing experience
or education is shown as not detected and receives zero for that component
when the job requires it.

The system supports recruiters by applying consistent predefined matching
criteria during initial screening. It supports shortlisting only and does not
replace human hiring decisions; the recruiter makes the final decision. A
candidate's match score compares the available resume information with the
entered job criteria and is not a conclusion about that candidate's overall
ability. The system has not been evaluated for fairness, so no claim is made
that it removes or reduces bias.

See the [evaluation methodology](./backend/eval/METHODOLOGY.md) and [resume privacy policy](./backend/PRIVACY.md) for the current scoring formula, skill-matching behavior, retention/deletion controls, and deployment security requirements.
Resumes currently belong directly to jobs (`backend/app/models/models.py`), and the app does not create a standalone cross-job candidate profile entity.

The frontend uses the authenticated job CRUD routes, resume batch/list/delete/
reparse routes, and the scoring-runs routes. A single resume is uploaded as a
one-file batch. The older semantic-only `GET /jobs/{job_id}/resumes/rankings`
route is deprecated, read-only, and intentionally not used by the UI; the
dashboard uses the stored four-component scoring-run API instead.

## Requirements

- Python 3.11 or newer
- Node.js 20.19+ or 22.12+ and npm
- Docker with the Compose plugin
- Git

## Install

Clone the repository, then create the backend environment file:

```sh
git clone <repository-url>
cd smart-resume-screener
cp backend/.env.example backend/.env
```

Edit `backend/.env` before starting services. Replace the placeholder JWT
secret and database password with local values, and use the same database
credentials in `DATABASE_URL` and the `POSTGRES_*` settings. If the password
contains URL-reserved characters, percent-encode it in `DATABASE_URL`. Keep
`.env` local and do not commit secrets. The checked-in
[`backend/.env.example`](./backend/.env.example) contains placeholders only.

The template's local-demo settings are:

```dotenv
APP_NAME=Smart Resume Screener
DEBUG=True
JWT_SECRET_KEY=replace-with-a-long-random-secret
DATABASE_URL=postgresql://admin:change-me@localhost:5433/resume_screener
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=60
REFRESH_TOKEN_EXPIRE_DAYS=30
INVITE_DAYS=7
RESUME_RETENTION_DAYS=180
RESUME_ORPHAN_UPLOAD_HOURS=24
RESUME_QUEUE_REDIS_URL=redis://localhost:6379/0
RESUME_QUEUE_NAME=resume-processing
RESUME_QUEUE_SOCKET_TIMEOUT_SECONDS=5.0
RESUME_BATCH_MAX_FILES=100
RESUME_BATCH_MAX_BYTES=104857600
RESUME_BATCH_CHUNK_SIZE=10
RESUME_MAX_UPLOAD_FILES_PER_MINUTE=100
RESUME_MAX_PENDING_PER_RECRUITER=500
RESUME_PROCESSING_TIMEOUT_SECONDS=120
RESUME_OCR_ENABLED=False
RESUME_OCR_MAX_PAGES=5
RESUME_OCR_PAGE_TIMEOUT_SECONDS=15
CORS_ORIGINS=http://localhost:5173
POSTGRES_USER=admin
POSTGRES_PASSWORD=change-me
POSTGRES_DB=resume_screener
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
OTP_EXPIRE_SECONDS=300
OTP_MAX_ATTEMPTS=5
OTP_RESEND_COOLDOWN_SECONDS=60
OTP_MAX_REQUESTS_PER_WINDOW=5
OTP_RATE_LIMIT_WINDOW_SECONDS=900
EMAIL_PROVIDER=console
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=
SMTP_USE_TLS=True
RESEND_API_KEY=
EMAIL_FROM=no-reply@smart-resume-screener.local
AUTH_REQUIRE_2FA_DEFAULT=False
AUTH_ALLOW_UNVERIFIED_REGISTER=False
GOOGLE_REDIRECT_URIS=postmessage
OTP_IP_MAX_REQUESTS_PER_WINDOW=50
AUTH_LOGIN_MAX_ATTEMPTS=10
AUTH_LOGIN_IP_MAX_ATTEMPTS=100
AUTH_LOGIN_WINDOW_SECONDS=900
OPS_ADMIN_ENABLED=False
OPS_ADMIN_PATH=/admin
OPS_ADMIN_USERNAME=
OPS_ADMIN_PASSWORD_HASH=
OPS_ADMIN_SESSION_MAX_AGE_SECONDS=3600
OPS_ADMIN_LOGIN_MAX_ATTEMPTS=10
OPS_ADMIN_LOGIN_WINDOW_SECONDS=900
OPS_ADMIN_ACTOR_EMAIL=ops-admin@system.local
```

Use the same username, password, and database name in `DATABASE_URL` and the `POSTGRES_*` values. If the password contains URL-reserved characters, percent-encode it in `DATABASE_URL`. Keep `.env` local and do not commit secrets.

Start PostgreSQL and Redis from the repository root:

```sh
docker compose up -d db redis
```

Install the Python dependencies and migrate the database:

```sh
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
alembic upgrade head
```

The requirements install the pinned spaCy English model used by resume parsing.
To use the optional scanned-PDF OCR extension, set `RESUME_OCR_ENABLED=True`
in the worker's environment (for the local worker, in `backend/.env`) and
install the Tesseract executable and English language data on the worker. On
macOS, install it with `brew install tesseract`; on Debian/Ubuntu, install
`tesseract-ocr` and `tesseract-ocr-eng`. Restart the worker after changing the
setting. OCR runs locally and does not send resume pages to an external
service. It is limited to five pages per PDF and 15 seconds per page. Resume
matching downloads the `all-MiniLM-L6-v2` model on its first use, so the first
match may take longer.

### Skill extraction and recruiter review

Resume skills are identified with a small project-maintained dictionary and
case-insensitive whole-term keyword matching, not spaCy's general-purpose
named-entity recognition. Known aliases are normalized (for example, `JS` to
`JavaScript`); plausible entries under a resume's Skills heading can also be
kept even when they are not in the dictionary. Generic soft-skill words are
only detected from a labelled Skills section to avoid counting ordinary prose.
This is a deterministic aid, not proof of proficiency, so recruiters should
review the extracted list.

Recruiters with write access can edit each processed resume's skills in the
role page. Saved aliases are normalized and duplicates removed. The reviewed
list supplies the required-skills component while the original resume text is
left unchanged for semantic comparison. Any edit makes the current ranking
stale; rerun scoring to see the revised breakdown. Reprocessing a resume
extracts skills again and clears the review marker. The curated vocabulary and
aliases are in `backend/app/services/skill_dictionary.py`.

## Demo and deployment plan

The MVP demonstration runs on one machine; it is not currently deployed to
Vercel or Render. PostgreSQL and Redis run in Docker with named local data
volumes. The React development server, FastAPI API, and resume worker run on
the same demo machine. This keeps local resume storage private and lets the API
and worker share `backend/app/uploads`.

Resume originals are held in that private local directory only while queued
and are deleted after processing. Authorized organization members can view the
extracted text and parsed details in the job page; the original PDF/DOCX layout
is not retained or viewable. Extracted resume text, parsed details, and match
results remain in PostgreSQL according to the retention policy. The
sentence-transformer `all-MiniLM-L6-v2` model runs locally in the FastAPI
process; its model artifact is downloaded on first use and cached on that
machine. If enabled, OCR runs in the local worker using Tesseract.

Resume workers process each file with a 120-second hard timeout. Start one
worker in a separate terminal from `backend/`; a Redis lock prevents a second
worker instance from starting:

```sh
.venv/bin/python -m app.worker
```

The API and worker must run on the same host and share the private local upload
directory (`backend/app/uploads`). The original PDF/DOCX stays there only while
queued and is deleted after processing.

## AI model limits (#11)

The MVP supports English resumes only. Resume parsing and OCR are configured
for English; Khmer and other languages are not supported or evaluated.

The semantic matching model is `all-MiniLM-L6-v2`. Its Sentence-Transformers
configuration sets a maximum input length of 256 WordPiece tokens, including
special tokens. To avoid silent tokenizer truncation, `semantic_score()` in
`backend/app/services/scoring.py` divides resume text by recognized headings
and groups of up to eight lines, then splits both the job query and every
resume chunk into tokenizer-bounded windows (`_token_chunks()`, capped at
`max_seq_length - special_tokens`). Query chunk embeddings are mean-pooled
(L2-normalized), and the top three resume-chunk cosine similarities are
averaged and mapped from `[0.05, 0.60]` onto `[0, 100]`. Very long documents
still split context across windows and incur additional inference work.

The batch target is at most 100 files and 100 MiB total
(`RESUME_BATCH_MAX_FILES`, `RESUME_BATCH_MAX_BYTES`), with each file limited to
5 MiB. The configured upper bounds cannot exceed those values. Uploads are
rate-limited to 100 files per organization in a rolling minute, queued work is
capped at 500 resumes per organization, and the worker processes one resume at
a time. Batch items are persisted and enqueued in chunks of at most 10. These
are resource bounds, not a guarantee that every 100-file batch finishes within
a fixed time; enforce a request-body cap at the deployment boundary to include
multipart overhead.

For a local, indicative measurement, one 771-word synthetic resume (53 lines)
was scored using the actual scoring function on an Apple M3 Pro with 19 GB
memory. With the model already cached locally, the first score, including model
loading, took 2.844 seconds; five warm scores took 0.024–0.025 seconds each.
The Python process reached a 579 MiB peak resident set size, including Python,
ML libraries, and the model. This is a single local spot measurement, not a
deployment sizing guarantee; parsing, queue delay, database work, and
concurrent requests are not included.

Model weights are cached on disk after first use, but generated text embeddings
are not persisted. Each scoring run re-encodes the job query and resume chunks;
the score breakdown is persisted instead. Re-scoring therefore repeats
embedding inference.

Cloud deployment is future work, not part of the current demo plan. A future
Vercel frontend would need a separately hosted FastAPI API and worker (Render
or equivalent), managed PostgreSQL, and authenticated/durable Redis. Because
the current filesystem is local to one host and is not cloud object storage,
the API and worker would also need configured shared encrypted persistent
storage before processing real resumes on separate services. The transformer
model currently loads in the API process, not in the frontend or worker.
Until persistent file sharing and deployment are implemented and tested, do
not deploy real candidate resumes to Vercel/Render; any hosted preview should
use synthetic/anonymized data or metadata only.

## Organizations and access

Jobs and their candidate data belong to an organization. Existing accounts and
jobs are migrated into a personal organization for the original recruiter.
Users can belong to multiple organizations and switch the active organization
in the app. API requests are scoped to that membership; another organization's
jobs are returned as not found.

| Role | Permissions |
|---|---|
| Owner | Read all organization data; create/edit jobs; manage resumes and scoring; delete jobs; invite, change, and remove members; grant admin membership. |
| Admin | Same job and resume permissions as owner; manage invitations and non-admin members. Only the owner can grant admin membership. |
| Recruiter | Read organization data; create/edit jobs; upload, reparse, and delete resumes; run scoring. Cannot delete jobs or manage members. |
| Viewer | Read jobs, resumes, processing progress, and scoring results; filter and export a selected CSV shortlist. Cannot change data or run scoring. |

Invitations are created by an owner or admin, expire after `INVITE_DAYS` days (default 7; must be a positive integer), and can
only be accepted by an account with the invited email address. Organization
invitations do not send emails automatically: the inviter shares the one-time
token manually. Owner-initiated ownership transfer (`POST /organizations/{id}/transfer-ownership`)
and platform-admin ownership recovery (`POST /organizations/{id}/recover-ownership`)
are supported while maintaining a single active owner per organization.

### Bootstrapping a Platform Admin

Platform Admin is a user-level permission separate from organization roles (`owner`, `admin`, `recruiter`, `viewer`). Organization roles never grant Platform Admin privileges, and no public HTTP endpoint exists to grant them.

To promote an existing active user account to Platform Admin from `backend/`, run:

```sh
.venv/bin/python -m app.promote_platform_admin --email admin@example.com
```

The command normalizes the email address, verifies that the account already exists and is active, refuses to create accounts automatically, and requires typing `yes` at an interactive confirmation prompt before saving the change.

Creating an organization via `POST /organizations/` or reviewing workspace requests via `/organization-requests/` requires an active Platform Admin, or operators can use the server-rendered FastAPI Ops Admin console (`OPS_ADMIN_PATH`, default `/admin`, disabled by default when `OPS_ADMIN_ENABLED=False`). Generate a bcrypt hash for `OPS_ADMIN_PASSWORD_HASH` via `.venv/bin/python -m app.ops_admin.hash_password` (isolated HTTP-only cookie auth + CSRF protection; the frontend does not expose `/admin/*` UI routes). The organization creation endpoint accepts `{"name": "..."}` and an optional `"owner_email"` to assign an existing active user as the initial `owner`; when `"owner_email"` is omitted, the creator becomes the initial `owner`. With `AUTH_ALLOW_UNVERIFIED_REGISTER=False` (the `.env.example` default), direct `POST /auth/register` returns `403`: public registration uses email-verified OTP (`/auth/register/start` + `/auth/register/verify`), passwordless Email OTP (`/auth/otp/request` + `/auth/otp/verify`), or Google OAuth (`/auth/google`), creating only an active user account with zero organization memberships until the user accepts an invitation, submits an organization request, or is provisioned an organization.

## Resume privacy and retention

Only authenticated organization members with access to a job's organization
can view its resumes. PDF and DOCX uploads must have a matching extension, MIME
type, and document structure; queued files use random storage names and
owner-only permissions. Each batch accepts at most 100 files and 100 MiB total,
with a 5 MiB per-file cap; uploads are limited to 100 files per organization
per rolling minute and each organization may have at most 500 queued or
processing resumes. One worker processes one resume at a time and persists
batch items in chunks of 10. Progress and per-file retry are available from
the job page, and one failed file does not stop other files. The original is deleted after
processing; extracted resume text and parsed candidate details remain in the
database until an authorized recruiter deletes them or the retention period
expires.

The default retention period is 180 days and can be changed with `RESUME_RETENTION_DAYS`. Run the cleanup command daily from `backend/` (for example, schedule it with cron) so expired resume records, candidate details, scores, and stale upload files are removed:

```sh
.venv/bin/python -m app.cleanup_expired_resumes
```

Example daily cron entry (replace the path with the absolute backend directory):

```cron
0 3 * * * cd /path/to/smart-resume-screener/backend && .venv/bin/python -m app.cleanup_expired_resumes
```

Deleting a resume through `DELETE /jobs/{job_id}/resumes/{resume_id}` immediately removes its stored text, parsed details, and score rows. Owners and admins can delete jobs. Seed data does not have a built-in password: set `SEED_RECRUITER_PASSWORD` to a unique password of at least 16 UTF-8 bytes before running `python -m app.seed`. Do not use real resumes without permission; use anonymized or synthetic demo data.

Install frontend packages in another terminal from the repository root:

```sh
cd frontend
npm ci
```

## Run locally

Start the backend from `backend/` with its virtual environment active:

```sh
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Start the frontend from `frontend/`:

```sh
npm run dev
```

Open the app at <http://localhost:5173>. The API docs are at <http://localhost:8000/docs>, and the API health endpoint is <http://localhost:8000/>.

## Stop services

Stop the frontend and backend with `Ctrl+C`. Stop PostgreSQL while keeping its data with:

```sh
docker compose stop db
```

To stop PostgreSQL and delete its local data volume, run `docker compose down -v` from the repository root.

## Windows PowerShell notes

Create and activate the backend virtual environment with:

```powershell
cd backend
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If script activation is blocked, allow it for the current PowerShell process with `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`, then activate again. The remaining Python commands are the same. Run the frontend commands from `frontend/` in a second terminal.

## Documentation & Verification Commands

Tracked documentation and evaluation governance files in this repository:

- [Backend Data Privacy & Retention Policy](./backend/PRIVACY.md)
- [Ranking Evaluation Methodology](./backend/eval/METHODOLOGY.md)
- [Synthetic Evaluation Rubric (`synthetic_v1`)](./backend/eval/data/synthetic_v1/RUBRIC.md)
- [Engineering & Evaluation Rules](./AGENTS.md)

### Verification Commands

Run evaluation, unit, and build checks from the respective component directories:

```sh
# Validate evaluation datasets (explicit --data-dir required)
cd backend && .venv/bin/python -m eval.validate --data-dir eval/data
cd backend && .venv/bin/python -m eval.validate --data-dir eval/data/synthetic_v1

# Run evaluation & dual-review tests (86 tests)
cd backend && .venv/bin/python -m pytest -v eval/tests

# Run full backend + eval PostgreSQL suite (464 tests: 378 backend + 86 eval; uses resume_screener_test)
cd backend && set -a && source .env.test && set +a && .venv/bin/python -m pytest -q --import-mode=importlib tests/ eval/tests/

# Run full backend verification script (uses dedicated resume_screener_test database)
cd backend && set -a && source .env.test && set +a && ./verify.sh

# Run frontend unit tests (178 tests), lint, and production build
cd frontend && npm test && npm run lint && npm run build
```
