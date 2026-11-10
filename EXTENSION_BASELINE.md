# Extension development baseline

## Known-good MVP baseline

- Baseline commit: `0b45c56` (`Improve evaluation, privacy, and recruiter workflows`).
- Extension branch created from that commit: `extension/implementation-roadmap`.
- The baseline commit is already recorded in Git; do not rewrite or amend it.
- The evaluation output update in `backend/eval/results/dev_latest.json` was
  already present as an unstaged worktree change when this branch was created.
  It is not part of the baseline commit and must be reviewed separately.

The following checks passed against this baseline on 2026-11-10:

- Backend: 109 tests passed using the dedicated PostgreSQL `resume_screener_test`
  database.
- Evaluation harness: 21 tests passed.
- Frontend: 4 utility tests passed, ESLint passed, and the Vite production
  build passed.

Repeat these checks after changes that can affect MVP behavior. Backend tests
must use a dedicated PostgreSQL database whose name ends in `_test`; never point
the test suite at a production or personal data database.

## MVP baseline resource limits

| Resource | Current behavior or limit | Important caveat |
|---|---|---|
| Upload file types | PDF and DOCX only; extension, MIME type, and document structure are checked. | Scanned/image-only PDFs are rejected; OCR is not available. |
| Per-file size | 5 MiB maximum. | Enforced by the application upload route. |
| Files per batch | 20 maximum at the baseline commit. | Files were processed synchronously, one by one. |
| Maximum file payload per batch | 100 MiB (20 × 5 MiB). | No separate total multipart-request byte cap was configured in the baseline. |
| DOCX archive expansion | At most 1,000 archive entries and 25 MiB total uncompressed entry size. | This is a structural safety check, not a general CPU or memory quota. |
| PDF pages / processing time | No explicit PDF page-count, parser timeout, worker, or per-request processing-time limit. | The baseline did not include asynchronous processing. |
| Languages | English parsing only. | The parser loads spaCy's English model; other languages are not supported or evaluated. |
| Model execution | Sentence-transformer inference runs in the application process. | The model artifact may be downloaded on first use; resume text is not intentionally sent to a hosted inference API. |

These describe the committed MVP baseline, not the current extension branch.

## Step 1 asynchronous processing limits

The extension branch increases intake to at most 100 files and 100 MiB of
payload per batch, while retaining the 5 MiB per-file limit. It accepts at most
500 queued or processing resumes per recruiter. A resume task has a hard
120-second worker timeout; the documented local setup runs one worker process
and therefore parses one resume at a time. Batch items and status are stored in
PostgreSQL, while Redis stores only task references. Uploaded originals remain
in the private shared local upload directory only until processing completes,
then are deleted. The API and worker must share that directory.

Text-based PDFs still have no general page-count limit or per-worker CPU/memory
quota. Total request size is checked after multipart parsing; deployments must
enforce a request-body cap, encrypted durable Redis storage, and worker
resource limits at the infrastructure boundary. Do not treat these settings
as a capacity guarantee for arbitrary high-volume traffic.

## Step 2 scanned PDF OCR limits

The worker now detects PDFs with insufficient selectable text and applies
English Tesseract OCR locally; ordinary text-based PDFs continue through the
existing text extractor without OCR. Scanned PDFs are limited to five pages,
each page is rendered at no more than 2,048 pixels per edge or four megapixels,
and Tesseract is limited to 15 seconds per page. The existing 120-second worker
timeout remains the overall hard limit. Missing Tesseract, timeout, unreadable
text, and page-limit failures are recorded per file, without stopping other
batch items. Install Tesseract with English language data on every worker host.

## Resume data allowed in the current extension

- Process only PDF/DOCX resumes that the user is authorized to use. Evaluation
  and demo data must be permissioned and anonymized or synthetic.
- Scanned PDF OCR is English-only, runs locally, and is bounded to five pages
  and 15 seconds per page. No resume page is sent to a hosted OCR service.
- The original uploaded file is temporarily stored under a random filename
  with restrictive local permissions, then deleted after parsing or failure.
- Extracted resume text, parsed contact/details, and scoring results are stored
  in the database. They are personal data and are available only through
  authenticated, job-owner-checked routes.
- Resume records and derived fields are retained for at most 180 days by
  default, unless deleted earlier. The deployment operator must schedule the
  cleanup command; backups require a separate deletion/expiry policy.
- Do not log resume text, commit candidate data, or use real resumes without
  permission.

See [backend/PRIVACY.md](./backend/PRIVACY.md) for the operational privacy and
retention policy.

## Database change policy

For every schema change:

1. Create an Alembic revision in `backend/` with:

   ```sh
   alembic revision --autogenerate -m "describe change"
   ```

   A reviewed handwritten migration is also acceptable.
2. Inspect the generated migration and test both upgrade and downgrade behavior
   against a dedicated test database.
3. Apply changes with `alembic upgrade head`; application startup must not
   mutate production schemas.
4. Back up production data and use the deployment migration process before
   releasing application code that depends on a new schema.

Never edit a production database schema manually. Never use `Base.metadata` or
test fixtures to create or alter production tables.

## Repeatable verification commands

From `backend/`, set `TEST_DATABASE_URL` to a dedicated PostgreSQL database
ending in `_test`, then run:

```sh
.venv/bin/python -m pytest -q
.venv/bin/python -m pytest -q eval/tests
.venv/bin/python -m eval.validate
```

From `frontend/`, run:

```sh
node --test src/utils/*.test.js
npm run lint
npm run build
```

The evaluation dataset currently validates structurally but remains
exploratory. Do not run or report a confirmatory final test evaluation until a
fresh, independently reviewed, permissioned test split is ready; see
[backend/eval/METHODOLOGY.md](./backend/eval/METHODOLOGY.md).
