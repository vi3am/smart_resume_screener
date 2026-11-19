# Ranking evaluation protocol

## Dataset and scope

The active benchmark dataset is `eval/data/synthetic_v1/` (`synthetic-it-roles-v1`),
containing **5 fictional English job postings, 30 distinct synthetic resume
profiles, and 150 owner-reviewed posting/resume pairs** in
`labels_owner_review_v2.csv` with attestations in
`review_status_owner_review_v2.json`. The whole-job split places
`synthetic_job_01` and `synthetic_job_02` in `dev` and `synthetic_job_03`,
`synthetic_job_04`, and `synthetic_job_05` in `test`; historical test job `p3`
is excluded. Persisted JSON results are stored in
`eval/data/synthetic_v1/results/dev_latest.json` and
`eval/data/synthetic_v1/results/test_latest.json` (note: the `2026-11-19`
`--again` run in `test_runs.log` was an authorized reproducibility run to
recover the JSON artifact previously written to `/tmp`, with identical
`hybrid_v2` code, weights, dataset SHA-256 `f5724c4c...`, and metrics
`P@5=0.667`, `MRR=1.000`). Synthetic profiles support controlled evaluation
with a single human reviewer (`reviewer_count: 1`), and do **not** establish
real-world hiring accuracy, fairness, or generalization.

The legacy dataset directly under `eval/data/` (**3 job postings, 20 resume
texts, and 60 labels**, with only 1 held-out posting `p3`) is preserved as a
historical exploratory development record and must not be reported as a
validated benchmark.

Include resumes with missing contact details, missing skills/education or
experience, and non-standard text layouts (tables, columns, tabs, and bullets).
The parser regression suite already exercises these cases in
`../tests/test_parser_fields_regression.py`; these are parser tests, not
additional labelled ranking examples. Scanned PDFs are outside the English,
text-based PDF/DOCX MVP and must be rejected rather than included as a parsing
success.

## Human reference judgements

Each posting is one ranking query. The student/project owner is the primary
human reviewer. Review every posting/resume pair without looking at system
scores, using the binary rubric in [`data/RUBRIC.md`](./data/RUBRIC.md), and
record a short evidence-based rationale. The rubric's labels are the human
reference: `1` means suitable for an interview shortlist; `0` means not
suitable. This defines relevance groups, not an exact human ordering among
resumes with the same label. The system is evaluated on whether relevant
resumes appear early, not on a made-up tie-break among equally labelled
candidates.

Use the blind review command to revisit labels without displaying their
current values:

```sh
cd backend
python -m eval.label --review
```

At each prompt, enter `s <fresh reason>` only after re-deciding the label from
the rubric, or enter `0 <reason>` / `1 <reason>` to change it. The CLI writes
the rationale to `labels.csv`. The current CSV has 60 labels but no rationales;
the existing labels therefore cannot be treated as independently auditable
ground truth. A mentor may audit a sample if available, but until a second
reviewer has independently labelled pairs, do not report inter-rater
agreement.

## Split and comparison

Split by **whole posting**, never by individual resume/posting pair, so resumes
for one job cannot leak between tuning and evaluation. Use at least 2 dev
postings and 3 untouched test postings in the 5-posting target. Select and
record the split before tuning. Do not tune against test results; if test
results are inspected and used to change the system, acquire and document a
new held-out set before claiming confirmation.

For each held-out posting, compare the ranked output from:

* exact expected random-order baseline;
* required-skill overlap;
* semantic-only scoring;
* the weighted hybrid; and
* hybrid ablations that remove one component at a time.

Report **Precision@3**, **Precision@5**, and reciprocal rank (RR) for each
posting, plus their macro averages (MRR is mean reciprocal rank across
postings). P@K is the count of human-labelled relevant resumes in the first K
positions divided by K. RR is the inverse position of the first relevant
resume. The JSON report includes each scored method's top-five anonymized
resume IDs and their human relevance labels, so the prediction can be checked
directly against the reference. The random baseline is an exact expected score
and therefore has no single top-five list. These metrics evaluate shortlist
relevance; they do not prove fairness, hiring quality, or suitability for
autonomous hiring.

## Current evidence limitations

The existing set does not meet the reporting target: 3 postings x 20 CVs,
only 1 held-out posting, no recorded label rationales, and unresolved candidate
independence, source quality, blind-review, and split-provenance checks. The
held-out posting has only 2 relevant labels. Results from it are **exploratory**
and must not be presented as a validated accuracy estimate or evidence of
generalization.

`data/review_status.json` records whether review conditions have actually
been verified. Do not change its flags to `true` without evidence in
[`data/PROVENANCE.md`](./data/PROVENANCE.md). Do not manufacture labels,
provenance, or reviewer evidence. No real candidate data may be committed.

## Commands

From the repository root, run from `backend/`:

```sh
python -m eval.validate
python -m pytest -q eval/tests
python -m eval.run --output /tmp/smart-resume-eval-dev.json
```

`eval.run` evaluates dev postings by default. `python -m eval.run --final`
refuses to score or log a test run while any readiness warning remains. Only
after establishing a fresh, untouched test split and documenting all review
evidence will it proceed. The test-run log blocks repeat final runs unless
`--again` is supplied; a repeated test run must be disclosed as test-set reuse,
not used as fresh confirmation. The `--output` option allows checking a dev
report without replacing the checked-in `eval/results/*_latest.json` artifact.

## Versioned synthetic review set

The legacy `eval/data/synthetic_v1/labels.csv` and its prior review status are
preserved as historical records. Fresh decisions go to the separate
`labels_owner_review_v2.csv`; the fresh-review command does not open the legacy
labels or status files. Its first run presents all 150 job/profile pairs.
After an interruption, rerun the same command: it resumes pending pairs and
skips decisions already saved to the v2 file.

```sh
cd backend
python -m eval.review_synthetic --dataset synthetic_v1 --fresh --reviewer "project owner"
```

At each prompt, enter `1` or `0` using `data/synthetic_v1/RUBRIC.md`, followed
by a short reason citing evidence in that job and resume. Enter `q` at either
prompt to stop; every accepted decision is saved immediately. The tool shows
the full job requirements and resume. It does not display old labels, old
rationales, scores, or rankings, and it does not generate the decision or
rationale.

To review only one job, add `--job synthetic_job_01`. A deliberate
reconsideration requires `--reconsider`, `--job`, and `--resume-id`, for
example:

```sh
python -m eval.review_synthetic --dataset synthetic_v1 --reconsider --job synthetic_job_01 --resume-id SYN-001 --reviewer "project owner"
```

The current v2 row is replaced only after a new valid label and rationale are
entered; the superseded v2 decision is first preserved in
`labels_owner_review_v2_history.csv`. This history is not displayed during the
reconsideration.

Validate the v2 review output and its separate attestation file with:

```sh
python -m eval.validate --data-dir eval/data/synthetic_v1 --review-file labels_owner_review_v2.csv --review-status-file review_status_owner_review_v2.json
```

Structural readiness, row-level review completion, owner attestations, and
evaluation readiness are reported separately. The workflow never sets owner
attestations. Only after the owner confirms the candidate set was reviewed and
labels were entered without consulting scores may those claims be attested in
`review_status_owner_review_v2.json`. No ranking evaluation should be run
before that check and separate approval.
