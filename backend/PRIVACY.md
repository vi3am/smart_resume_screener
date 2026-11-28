# Resume data privacy policy

Resumes and extracted candidate details are personal data. Use only material
provided with permission and anonymize it before using it as demo or evaluation
data.

## Human decisions and score limitations

The system supports recruiters by applying consistent predefined matching
criteria during initial screening. It supports shortlisting only and does not
replace human hiring decisions; the recruiter makes the final decision. A
match score compares available resume information with the entered job
criteria and is not a conclusion about a candidate's overall ability. The
system has not been evaluated for fairness, so no claim is made that it removes
or reduces bias.

## Access and upload controls

- Resume endpoints require authentication and verify organization membership
  and role permissions on the parent job. The job, its resumes, batches, and
  score runs are scoped to the same organization.
- Only authorized organization members can access resume data. Owners, admins,
  and recruiters may upload, reparse, or delete resumes and run scoring. Owners
  and admins may delete jobs. Viewers may read job and candidate data,
  processing progress, and scoring results, but cannot mutate data or run
  scoring. Requests for jobs outside a user's organizations are hidden as
  not-found responses.
- Owners and admins can manage invitations and members. Only owners can grant
  admin membership or transfer ownership (`POST /organizations/{id}/transfer-ownership`).
  Ops/platform admins can execute emergency ownership recovery
  (`POST /organizations/{id}/recover-ownership`) while preserving a single active
  owner per organization.
- Invitations expire after seven days, are single-use, and require the invitee
  to authenticate with a verified email matching the invitation. Organization
  invitations do not send emails automatically (inviters share tokens manually);
  Email OTP sign-in, email-verified registration (`POST /auth/register/start` and
  `/auth/register/verify`), and Email 2FA use the configurable email delivery service
  (`app/services/email.py`: `console`, `smtp`, or `resend`).
- Authentication and operations tables (`auth_otp_challenges`, `user_oauth_accounts`,
  `organization_requests`) store only minimum operational fields: OTP codes are
  stored as salted/HMAC digests with short expiry (`OTP_EXPIRE_SECONDS`) and staged
  registration payloads are cleared upon verification or consumption; OAuth rows
  store provider subject/email bindings without storing OAuth access tokens.
- An optional server-rendered FastAPI operations console (`/ops-admin`, disabled by
  default when `OPS_ADMIN_ENABLED=False`) uses an isolated signed HTTP-only cookie
  session, CSRF protection, and query-level projection/redaction so password hashes,
  OTP digests/payloads, raw resume text, parsed resume JSON, and upload storage keys
  are never exposed in ops views.
- The required MVP resume formats are text-based PDF and DOCX, in English
  only; Khmer and other languages are unsupported. Scanned/image-only PDF OCR
  is an optional extension implemented in the current worker, disabled by
  default, and not required for MVP. Enable it by setting
  `RESUME_OCR_ENABLED=True` in the worker environment; it uses local English
  OCR.
- DOCX paragraphs and table cells are extracted. PDF extraction follows the
  text order supplied by the PDF text layer; tables and two-column layouts may
  be incomplete or out of order. Decorative icons are not interpreted. OCR
  may recognize printed text but does not interpret icons or guarantee column
  reading order. Recruiters should verify parsed details against the original.
- With OCR disabled, a scanned PDF fails with: “Scanned or image-only PDFs are
  not supported unless optional OCR is enabled. Upload a text-based PDF or a
  DOCX.” With OCR enabled, an unreadable scan is marked failed with: “This
  scanned PDF did not yield enough readable English text after OCR. Upload a
  clearer, text-based PDF or a DOCX.” Empty DOCX files fail with “No readable
  text was found. Upload a readable PDF or DOCX file.” Corrupt or otherwise
  unreadable files fail independently with a generic valid/readable PDF or
  DOCX message.
  Missing name/email/skills do not fail an otherwise readable resume; these
  values remain null or empty, and the UI labels them as not detected. Required
  skills are checked against available text; absent required skills are shown
  as missing. Missing experience or education receives zero for the relevant
  component when required by the job.
- When enabled, OCR is limited to five pages per PDF and 15 seconds per page.
  PDF pages are
  rendered at a bounded resolution before Tesseract processing. The overall
  worker timeout remains 120 seconds. Unreadable scans, missing Tesseract, and
  pages over the OCR limit receive a per-file failure reason.
- Each file is limited to 5 MiB; a batch contains at most 100 files and
  100 MiB of file payload. Configuration cannot raise these limits. An
  organization may upload at most 100 files per rolling minute and have at
  most 500 queued or processing resumes at once. The application checks
  aggregate file bytes after multipart parsing; the deployment server/proxy
  must also enforce a request-body limit that includes multipart overhead.
  Batch rows are staged and queued in chunks of at most 10, and the singleton
  worker processes one resume at a time.
- Only `.pdf` and `.docx` extensions are accepted. The declared MIME type must
  match, and the service checks PDF signatures or required DOCX ZIP entries
  before storage. DOCX archives are limited to 1,000 entries and 25 MiB of
  uncompressed entry size.
- The original filename is kept only as a display value; it is never used as a
  storage path. Queued originals use random names in a private local directory
  shared by the API and worker, written with owner-only directory/file
  permissions, and are only parsed or OCR-processed; uploaded files are never
  executed.
- The queued original is deleted after processing succeeds or fails. Only
  extracted text, parsed details, and scores remain in the database.
- Redis stores the task queue with append-only persistence enabled by the
  development Compose service. Production Redis must have durable storage and
  appropriate authentication/TLS. Queue data contains task references, not
  resume text or file bytes.
- A resume processing task has a hard 120-second RQ timeout. The default local
  setup runs one worker process, so only one resume is parsed at a time.
  At most 500 resumes per organization can be queued or processing. Text-based
  PDFs do not have a general page-count limit, and there is no per-worker
  CPU/memory quota; deployment request limits and worker resource limits remain
  necessary.
- Resume parsing and OCR run in the worker process. OCR uses the local
  Tesseract executable with English language data; resume text and page images
  are not sent to a hosted OCR service. Install Tesseract on every worker host.
  Sentence-transformer inference
  still runs locally in the API process; its model artifact can be downloaded
  on first use. Resume text is not intentionally sent to hosted inference.
- The API and worker must share the same private upload directory. If running
  on separate hosts, mount encrypted persistent shared storage at the same
  path; local disk on one host is not shared across machines.
- The supported demo is a single local machine with PostgreSQL/Redis in Docker
  and the API and worker sharing that host's private upload directory. The
  application is not currently deployed on Vercel or Render and has no cloud
  object-storage integration. Do not process real resumes on separate hosted
  services until shared encrypted persistent storage is implemented and
  tested; hosted previews should use metadata and synthetic/anonymized samples.
- Sentence-transformer inference currently runs in the FastAPI process and
  loads/caches `all-MiniLM-L6-v2` locally. OCR runs in the worker using local
  Tesseract. Neither is configured as a hosted inference service.
- Generated text embeddings are transient and are not persisted; the database
  stores the resulting component scores, matched/missing skills, and scoring
  run metadata instead. The model's 256-token input limit and English-only
  scope are documented in the project acceptance criteria.
- Application error logs use operational identifiers such as job and batch
  item IDs. Do not log resume text, parsed personal fields, uploaded file bytes,
  passwords, or access/refresh tokens. Review exception messages and log
  output before exposing logs outside the trusted demo environment; automated
  log-redaction verification is not currently implemented.

Only process resumes the recruiter is authorized to use. Demo and evaluation
resumes must be permissioned and anonymized or synthetic. Do not commit resume
content or log extracted resume text.

## Retention and deletion

The MVP has no standalone candidate record: each resume record belongs to one
job, and its internal resume ID—not email or phone—is used to associate match
results. The same person uploaded to another job is not automatically linked.
An active or completed filename duplicate within a job is rejected, but
filenames do not establish identity; renamed duplicates are possible. Failed
uploads can be retried under the same filename and reuse the resume row.

Deleting a job with attached resumes is blocked; delete its resumes first.
Deleting a resume removes its extracted data and scoring results. See the
[database schema & ORM models](./app/models/models.py)
for the current entity relationships.

Resume records, extracted text, parsed details, and associated scores are kept
for at most `RESUME_RETENTION_DAYS` days (default: 180), unless the recruiter
deletes the resume earlier. Configure a daily scheduled task to run this command
from `backend/`:

```sh
.venv/bin/python -m app.cleanup_expired_resumes
```

Example daily cron entry (replace the path with the absolute backend directory):

```cron
0 3 * * * cd /path/to/smart-resume-screener/backend && .venv/bin/python -m app.cleanup_expired_resumes
```

An authorized organization recruiter can also delete a resume immediately using
`DELETE /jobs/{job_id}/resumes/{resume_id}`. This removes its extracted text,
parsed data, legacy score, and per-run score rows. The cleanup command also removes expired batch records and orphaned upload files left
behind by interrupted processing (after `RESUME_ORPHAN_UPLOAD_HOURS`, default 24 hours).

## Operational requirements

- Passwords are hashed with bcrypt; the plaintext password is not stored.
  Access JWTs are signed and expire after `ACCESS_TOKEN_EXPIRE_MINUTES`
  (default: 60 minutes). Refresh tokens are stored as hashes and expire after
  `REFRESH_TOKEN_EXPIRE_DAYS` (default: 30 days).
- `.env` files and common private-key/secret file patterns are ignored by
  `.gitignore`. Keep application, JWT, database, and provider credentials in
  local ignored environment files or a deployment secret manager; never
  commit them. Verify secret-scanning and repository history before publishing.
- Use only resumes supplied with permission. Real resumes with personal
  information must not be used for demos or evaluation without the data
  subject's permission; prefer anonymized or synthetic examples.
- Never use the seed script's demo account with a shared or production
  database.
- Schedule the cleanup task and verify its logs as part of deployment. The
  application does not create an operating-system scheduler automatically.
- Backups may retain deleted data according to the backup system's separate
  expiry policy; production deployments must define that policy too.
