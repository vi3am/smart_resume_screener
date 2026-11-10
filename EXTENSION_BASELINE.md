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

## Current resource and processing limits

| Resource | Current behavior or limit | Important caveat |
|---|---|---|
| Upload file types | PDF and DOCX only; extension, MIME type, and document structure are checked. | Scanned/image-only PDFs are rejected; OCR is not available. |
| Per-file size | 5 MiB maximum. | Enforced by the application upload route. |
| Files per batch | 20 maximum. | Files are processed synchronously, one by one. This is not large-volume ingestion. |
| Maximum file payload per batch | 100 MiB (20 × 5 MiB). | No separate total multipart-request byte cap is configured in the app; deployment proxy/server limits must be set and tested. |
| DOCX archive expansion | At most 1,000 archive entries and 25 MiB total uncompressed entry size. | This is a structural safety check, not a general CPU or memory quota. |
| PDF pages / processing time | No explicit PDF page-count, parser timeout, worker, or per-request processing-time limit. | Add bounded, asynchronous processing and operational resource limits before accepting large batches or untrusted high-volume traffic. |
| Languages | English parsing only. | The parser loads spaCy's English model; other languages are not supported or evaluated. |
| Model execution | Sentence-transformer inference runs in the application process. | The model artifact may be downloaded on first use; resume text is not intentionally sent to a hosted inference API. |

These are the current MVP facts, not a claim that the service is production
hardened for arbitrary files or large-volume workloads. Each extension must
define and enforce its own resource budget before release.

## Resume data allowed in the MVP

- Process only PDF/DOCX resumes that the user is authorized to use. Evaluation
  and demo data must be permissioned and anonymized or synthetic.
- Reject scanned PDFs; do not claim OCR support.
- The original uploaded file is temporarily stored under a random filename
  with restrictive local permissions, then deleted after parsing.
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
