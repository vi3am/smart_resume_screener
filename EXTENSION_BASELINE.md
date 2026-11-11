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

## Step 2 optional scanned PDF OCR limits

Scanned-PDF OCR is optional extension scope and is not required to meet the
text-based PDF/DOCX MVP. It is implemented but disabled by default; set
`RESUME_OCR_ENABLED=True` in the worker environment to enable it. For the
local worker, configure this in `backend/.env` and restart the worker.
The worker detects PDFs with insufficient selectable text and applies English
Tesseract OCR locally; ordinary text-based PDFs continue through the existing
text extractor without OCR. Scanned PDFs are limited to five pages,
each page is rendered at no more than 2,048 pixels per edge or four megapixels,
and Tesseract is limited to 15 seconds per page. The existing 120-second worker
timeout remains the overall hard limit. Missing Tesseract, timeout, unreadable
text, and page-limit failures are recorded per file, without stopping other
batch items. Install Tesseract with English language data on every worker host.

## Step 3 bulk upload limits

The current batch target is 100 files and 100 MiB total, with a 5 MiB
per-file limit. Intake is capped at 100 files per organization in a rolling
minute and at 500 queued/processing resumes per organization. The API stages
and enqueues items in chunks of at most 10; the singleton worker processes one
resume at a time, with the existing 120-second per-item timeout. Batch and
per-file results persist in PostgreSQL. Failed items can be retried by an
authorized recruiter by re-uploading a replacement file. A live local
Redis/RQ check accepted and processed 100 synthetic files sequentially and
confirmed temporary originals were removed. It did not establish a time
target or exercise the production `SpawnWorker` singleton-lock path. A
deployment must still impose a request-body cap for multipart overhead and
run durable Redis.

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

## Recruiter decision and fairness boundary

The system supports recruiters by applying consistent predefined matching
criteria during initial screening. It supports shortlisting only and does not
replace human hiring decisions; the recruiter makes the final decision. A
match score compares the available resume information with the entered job
criteria. It is not a conclusion about a candidate's overall ability. The
system has not been evaluated for fairness, so it must not be described as
removing or reducing bias.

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

## Evaluation evidence status and readiness

The evaluation tooling is implemented: it compares the random, skill-overlap,
semantic-only, hybrid, and component-ablation rankings and reports per-posting
P@3, P@5, and reciprocal rank, along with macro averages and the scored
methods' top-five IDs and reference labels. This verifies that the harness can
compare rankings; it does **not** establish that the current labels are
reliable or that the system is accurate.

### What “exploratory” means here

The current set has 3 postings, 20 resume texts, and 60 labelled
posting/resume pairs (each of the 20 resumes is judged against each of the 3
jobs). The harness can calculate ranking metrics for these records, but a
metric is only as trustworthy as the labels, candidates, and test procedure
behind it. “Exploratory” means the numbers describe what the current code did
on this particular, limited dataset; they are useful for checking the pipeline
and finding issues, but they are not a dependable estimate of performance on
new jobs or applicants.

The limitations are specific:

- **No rationales on any of the 60 labels:** the active CSV says whether a
  resume was marked suitable (`1`) or unsuitable (`0`), but not which
  experience or required skills supported that decision. A reviewer cannot
  audit the reasoning, consistently resolve borderline examples, or tell
  whether a label was based on the stated rubric. These labels therefore
  cannot yet serve as an auditable human reference.
- **Unverified source and candidate quality:** the repository does not
  establish where each resume came from or whether its use was permissioned.
  The files also include placeholder and very short samples, plus likely
  variants of the same candidate. Placeholders may not represent real resume
  content, short samples can omit evidence, and duplicate candidates can make
  the pool look larger than its true independent variety. An anonymized-looking
  file is not proof of synthetic origin, consent, or complete de-identification.
- **Blind review is not confirmed:** the current labels are not documented as
  having been decided while the reviewer was unaware of model scores. If a
  reviewer has seen scores first, those scores can influence borderline
  decisions and make evaluation look more favorable than an independent
  review. The harness hides the existing label during its review workflow, but
  that feature alone does not prove that the current labels were reviewed
  blindly.
- **Only one held-out posting:** the split reserves p3 as the test job, while
  p1 and p2 are development jobs used during system work. The test therefore
  measures just one job with its particular wording and skill mix; it cannot
  show whether the ranker behaves similarly across job types. p3 also has only
  two resumes labelled relevant, so its top-five result is based on very few
  positive examples. Prior exposure to scores or results also means this split
  cannot be assumed to be a fresh, untouched test.

Thus, P@3, P@5, and MRR are comparisons with the current labels—not proof that
the system has achieved a particular real-world “accuracy.” They do not prove
that a recruiter would agree with the labels, that performance generalizes to
other jobs, or that hiring is fair. They also do not validate the parser on
real-world document variety. Keep the results as exploratory evidence and
describe these limits whenever showing them.

The evaluation harness now blocks `--final` runs while any readiness warning
remains, so an unready dataset cannot be accidentally recorded as a
confirmatory test result. Development runs remain available for debugging and
are explicitly marked exploratory. The review flags remain unchanged because
no supporting audit record is available. Setting a flag to `true` would claim
that a check happened; it would not perform the check or make the evidence
valid. Do not add reasons, source permissions, reviewer actions, or
independence claims retroactively unless they can be substantiated.

The next evidence-building step is to create a fixed evaluation set of at
least 5 postings and 30 distinct resume profiles (150 judged pairs), with at
least 3 complete postings held out before tuning. This is a practical
project-level minimum, not a guarantee of statistical power. Prefer synthetic
English examples authored for this project and record how they were generated;
if using real resumes, record permission and anonymization checks. Check that
profiles are distinct, then have the student reviewer re-decide each label
using the rubric without seeing scores and record a brief evidence-based
rationale. Keep missing-field and non-standard-layout parser tests as separate
parsing evidence; they do not count as labelled ranking examples. Update
`data/review_status.json` only when each corresponding review has supporting
evidence recorded in `data/PROVENANCE.md`. If held-out results influence
changes to the scoring system, create a new untouched test split before making
a confirmatory claim.

See [backend/eval/METHODOLOGY.md](./backend/eval/METHODOLOGY.md) for the
protocol and commands, and
[backend/eval/data/PROVENANCE.md](./backend/eval/data/PROVENANCE.md) for the
current data limitations and required evidence.
