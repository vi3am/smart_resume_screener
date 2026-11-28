# Ranking Evaluation Protocol

## Dataset and Scope

The active benchmark directory is `eval/data/synthetic_v1/`, currently housing **`synthetic-it-roles-v2`** (Schema `2.0`, generated `2026-11-22`):

- **5 frozen fictional English job postings** (`synthetic_job_01` through `synthetic_job_05`; `postings.json` SHA-256 `0606e8c6990adc5ca3639e63e7898595b3d97fe9670fdc149d6fa6f8d88820ef`), unchanged from `v1`.
- **40 newly authored synthetic resume profiles** (`SYN-001` through `SYN-040`; 12 junior/early-career, 12 mid-level, 8 senior, 8 career changers/nontraditional paths).
- **200 candidate-job pairs** in `labels_review_template.csv` (`status: "pending_human_review"` in `review_status.json`, `0/200` reviewed).
- **Pinned experience reference date (`as_of`):** `2026-11-22` (explicitly declared in `manifest.json` as `"experience_reference_date": "2026-11-22"` and documented in `eval/data/synthetic_v1/RUBRIC.md`).

### Preserved Historical Records (Strictly Isolated)

1. **Archived `synthetic-it-roles-v1`:** Preserved completely in `eval/data/archive/synthetic_v1_pre_regeneration_20261122T030727Z/` (43 original files: 5 jobs, 30 profiles, 150 owner-reviewed pairs, original SHA-256 fingerprint `f5724c4c4a3e6d0a7d11fe5316b1d977f897e22541256a4bbec49ddf9ca03b85`, `as_of=2026-10-20`). Pre-existing result files in `eval/data/synthetic_v1/results/{dev,test}_latest.json` belong solely to this archived `v1` benchmark and must never be cited for `synthetic-it-roles-v2`.
2. **Legacy exploratory dataset (`eval/data/`):** 3 job postings (`p1`, `p2`, `p3`), 20 anonymized resumes (`cv_01`–`cv_20`), and 60 labels (`legacy-3-posting-20-resume-v1`, `as_of=2026-10-20`). Preserved as a historical exploratory record and must not be reported as a validated benchmark.

---

## Finalized Job-Disjoint Split (`Approach A`) and Limitations

`eval/data/synthetic_v1/split.json` is finalized (`status: "finalized"`, `approved_date: "2026-11-22"`, `split_type: "job_disjoint_shared_cv_pool"`):

- **Development split (`dev` — 2 jobs, 80 pairs):** `synthetic_job_02` (Frontend Developer, `associate`), `synthetic_job_03` (Data Analyst, `bachelor`).
- **Held-out test split (`test` — 3 jobs, 120 pairs):** `synthetic_job_01` (Junior Backend Developer, `associate`), `synthetic_job_04` (IT Support Officer, `high_school`), `synthetic_job_05` (Junior AI/ML Engineer, `bachelor`).
- **Excluded historical test job:** `p3`.

**Mandatory scope and research limitations:**

> The same 40 candidate profiles appear in both development and held-out test splits. Therefore, this evaluation measures generalization to unseen job postings within a shared synthetic candidate pool. It does not establish generalization to unseen candidates, real-world resumes, or real hiring populations.

- The development split contains only **two** job postings and the held-out test split contains **three**. Results must always be reported **per job as well as in aggregate**, and no claims of statistical significance or broad real-world generalization may be made.
- All five frozen postings specify `min_years_experience: 1` and omit explicit education-optional levels; `hybrid_v2` evaluates only `required_skills`, `min_years_experience`, `min_education_level`, and semantic similarity (`title + description + required_skills`), ignoring `preferred_skills` and `responsibilities`.
- **Production date-cache caveat:** Benchmark evaluation reads each dataset's pinned `experience_reference_date` (`2026-11-22` for `synthetic-it-roles-v2`, `2026-10-20` fallback for `v1`/legacy). Production scoring (`app/services/scoring_runs.py`) dynamically recomputes `years_of_experience(raw_text, as_of)` against each scoring run's UTC date whenever `raw_text` contains extractable dated experience entries, falling back to upload-time `Resume.parsed_data["years_experience"]` only when `raw_text` yields no extractable dated entries.

---

## Human Reference Judgements & Readiness Gates

- `eval/data/synthetic_v1/RUBRIC.md` defines the finalized blind-review rules across 8 skill-evidence tiers, required vs. preferred skill treatment, academic vs. commercial projects, irrelevant tenure/career changers, `2026-11-22` `Present` / missing-date rules, missing/varied education handling, unsupported summary claims, and exact Schema `2.0` enum definitions (`label`, `confidence`, `review_status`, `disagreement_status`, `adjudication_status`).
- `synthetic-it-roles-v2` currently holds `status: "pending_human_review"` with **zero inherited labels**. Before any benchmark evaluation can execute:
  1. Dual-review, agreement, adjudication, and readiness validation tooling (`eval/dual_review.py`, `eval/review_synthetic.py`, `eval/agreement.py`, `eval/adjudicate.py`, `eval/synthetic_dataset.py`) is implemented; no real reviewer labels or reviewer assignments have been created.
  2. Two distinct independent human reviewers must score all 200 pairs blindly against `RUBRIC.md` (`as_of = 2026-11-22`).
  3. Observed agreement, 2×2 confusion matrix, positive-class agreement, Cohen's kappa, and PABAK must be computed; every disagreement must be explicitly adjudicated; final labels must be consolidated and frozen; and `review_status.json` attestations, `label_provenance_record`, and `manifest.json` `file_hashes` must pass `eval.validate`.

---

## Dual-Reviewer Tooling, Isolation & Adjudication Workflow

All dual-review CLIs require explicit `--data-dir` selection (run from `backend/`). Use explicit non-empty human reviewer identifiers (`<REVIEWER_A_ID>`, `<REVIEWER_B_ID>`, `<ADJUDICATOR_ID>`) supplied at invocation time rather than hardcoded identities.

### 1. Independent File Layout

Under `<data-dir>/reviews/`:
- `reviews/reviewer_a.csv` & `reviews/reviewer_a_history.csv`: Independent Schema `2.0` (`13` columns) submissions and reconsideration history for slot `reviewer_a`.
- `reviews/reviewer_b.csv` & `reviews/reviewer_b_history.csv`: Independent Schema `2.0` submissions and reconsideration history for slot `reviewer_b`.
- `reviews/agreement_report.json`: Machine-readable inter-rater agreement report generated by `eval.agreement` (referencing SHA-256 digests and identities of both independent files).
- `reviews/adjudication.csv` & `reviews/adjudication_history.csv`: Explicit human adjudication records (preserving both reviewers' original labels, confidences, and `review_id`s alongside adjudicator identity, date, UTC timestamp, and rationale).
- Consolidated active review CSV (`labels_review_template.csv`): Written via `eval.adjudicate --consolidate --output ...` only after both independent files are complete and all disagreements are adjudicated.

### 2. Blind Review Commands & Isolation

Each reviewer runs `eval.review_synthetic` with `--reviewer-slot` (`reviewer_a` or `reviewer_b`) and their distinct `--reviewer <ID>`:

```sh
# Reviewer A: list remaining pending pairs (read-only)
python -m eval.review_synthetic --data-dir eval/data/synthetic_v1 --reviewer-slot reviewer_a --reviewer <REVIEWER_A_ID> --list-pending

# Reviewer A: start or safely resume blind review (press 'r' to view RUBRIC.md, 'q' to save and stop anytime)
python -m eval.review_synthetic --data-dir eval/data/synthetic_v1 --reviewer-slot reviewer_a --reviewer <REVIEWER_A_ID> --fresh

# Review a single pending pair, or reconsider an already-reviewed pair (retains prior row in *_history.csv)
python -m eval.review_synthetic --data-dir eval/data/synthetic_v1 --reviewer-slot reviewer_a --reviewer <REVIEWER_A_ID> --fresh --job synthetic_job_02 --resume-id SYN-001
python -m eval.review_synthetic --data-dir eval/data/synthetic_v1 --reviewer-slot reviewer_a --reviewer <REVIEWER_A_ID> --reconsider --job synthetic_job_02 --resume-id SYN-001

# Reviewer B uses --reviewer-slot reviewer_b and their own distinct <REVIEWER_B_ID>
python -m eval.review_synthetic --data-dir eval/data/synthetic_v1 --reviewer-slot reviewer_b --reviewer <REVIEWER_B_ID> --fresh
```

**What reviewers see:** Dataset identity (`dataset_version`, `schema_version`, `as_of=2026-11-22`), posting title/description/skills/experience/education/responsibilities, anonymized CV text, and `RUBRIC.md` (via `r`), in a slot-seeded deterministic random order per job.
**What reviewers never see via the CLI:** The other reviewer's file/decisions, model scores, candidate rankings, model explanations, evaluation `results/`, `dev`/`test` split membership, or archived `synthetic-it-roles-v1` labels.
**Security and operational limitation:** This isolation is **application-level separation** enforced by the CLI tools, not OS-level filesystem ACLs or cryptographic encryption. Two reviewers working directly on the same local machine account must not inspect `<data-dir>/reviews/` or `<data-dir>/results/` manually outside the CLI; for stricter separation, run independent sessions in separate user accounts or working copies and merge the two independent CSVs only at agreement time.

### 3. Completeness Validation & Agreement Calculation

A reviewer file is complete only when all 200 `(posting_id, cv_id)` pairs exist once with `review_status="reviewed"`, valid strict Schema `2.0` enums (`label` in `{"0", "1"}`, `confidence` in `{"high", "medium", "low"}`, ISO `YYYY-MM-DD` date, UTC/offset ISO-8601 `review_timestamp`, non-empty rationale and unique `review_id`), exact `dataset_version="synthetic-it-roles-v2"`, and a single consistent reviewer identity. Pending, missing, or duplicate rows block completion.

```sh
python -m eval.agreement --data-dir eval/data/synthetic_v1 --output eval/data/synthetic_v1/reviews/agreement_report.json
```

The report records overall and per-job counts of valid overlapping pairs, agreements, disagreements, observed agreement (`p_o`), 2×2 confusion matrix, per-reviewer positive/negative distributions, positive-class agreement, expected chance agreement (`p_e`), Cohen's kappa (returning `None` with explicit `kappa_status` when `p_e == 1.0` or zero overlapping pairs occur), PABAK (`2 * p_o - 1`), pair-level disagreements, and statistical-honesty caveats (high agreement reflects consistency under `RUBRIC.md`, not external correctness or statistical significance). Both original reviewer CSVs remain unmodified.

### 4. Disagreement Adjudication & Readiness Verification

Only after both `reviewer_a.csv` and `reviewer_b.csv` are 100% complete under distinct reviewer identities:

```sh
# Inspect conflicting pairs and adjudication status
python -m eval.adjudicate --data-dir eval/data/synthetic_v1 --list-disagreements

# Interactively adjudicate conflicts with explicit adjudicator rationale (never auto-selects A or B)
python -m eval.adjudicate --data-dir eval/data/synthetic_v1 --adjudicate --adjudicator <ADJUDICATOR_ID>

# Consolidate agreed + adjudicated rows into the active Schema 2.0 template
python -m eval.adjudicate --data-dir eval/data/synthetic_v1 --consolidate --output eval/data/synthetic_v1/labels_review_template.csv
```

Verify readiness before any benchmark evaluation:

```sh
python -m eval.validate --data-dir eval/data/synthetic_v1
```

`eval.validate` keeps `EVALUATION: blocked` until both independent submissions pass 200-pair Schema `2.0` completeness with distinct reviewer IDs, `reviews/agreement_report.json` matches both current file SHA-256 digests, all conflicting pairs have valid non-stale records in `reviews/adjudication.csv`, the consolidated CSV matches agreed/adjudicated decisions, `split.json` is `finalized`, `review_status.json` carries approved status + `labels_frozen: true` + `label_provenance_record` + all four owner attestations, and `manifest.json` `file_hashes` match on disk.

---

## Evaluation Metrics & Comparison Baselines

For each evaluated posting, compare ranked output from:
* Exact expected random-order baseline (no sampling);
* Required-skill overlap;
* Semantic-only scoring;
* Weighted hybrid (`DEFAULT_WEIGHTS`);
* Single-component ablations removing one component at a time.

Report **Precision@3**, **Precision@5**, and **reciprocal rank (RR)** per job, plus macro averages (`mean P@3`, `mean P@5`, `MRR`). Never tune against held-out test postings (`synthetic_job_01`, `04`, `05`).

---

## Explicit Dataset Selection Commands

All evaluation, validation, tuning, inspection, and evidence CLIs **require explicit `--data-dir` selection** and refuse silent fallback to the legacy 60-pair dataset. Run from `backend/`:

```sh
# Validate active v2 benchmark (must report pending/blocked until dual review completes)
python -m eval.validate --data-dir eval/data/synthetic_v1

# Explicitly inspect archived synthetic-it-roles-v1 (read-only historical check)
python -m eval.validate --data-dir eval/data/archive/synthetic_v1_pre_regeneration_20261122T030727Z

# Explicitly validate legacy exploratory dataset
python -m eval.validate --data-dir eval/data

# Isolated evaluation unit tests (offline, no database)
python -m pytest -q eval/tests
```

Once dual human review and owner attestations are complete (`EVALUATION: ready`):

```sh
python -m eval.run --data-dir eval/data/synthetic_v1 --output /tmp/smart-resume-eval-dev.json
python -m eval.peek --data-dir eval/data/synthetic_v1
python -m eval.tune --data-dir eval/data/synthetic_v1
python -m eval.evidence --data-dir eval/data/synthetic_v1
python -m eval.run --data-dir eval/data/synthetic_v1 --final
```
