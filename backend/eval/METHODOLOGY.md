# Ranking Evaluation Protocol

## Dataset and Scope

The active benchmark directory is `eval/data/synthetic_v1/`, housing **`synthetic-it-roles-v2`** (Schema `2.0`, generated `2026-11-22`, dual-reviewed and frozen `2026-12-03`, dataset SHA-256 `00cd2a386e30b79bdea430e42a0a865be63a6ca042fc00914f6e3d466ca4143c`):

- **5 frozen fictional English job postings** (`synthetic_job_01` through `synthetic_job_05`; `postings.json` SHA-256 `0606e8c6990adc5ca3639e63e7898595b3d97fe9670fdc149d6fa6f8d88820ef`), unchanged from `v1`.
- **40 newly authored synthetic resume profiles** (`SYN-001` through `SYN-040`; 12 junior/early-career, 12 mid-level, 8 senior, 8 career changers/nontraditional paths).
- **200 consolidated human-reviewed candidate-job pairs** in `labels_review_template.csv` (`status: "complete"`, `labels_frozen: true` in `review_status.json`, `200/200` reviewed across two independent blind reviewers: `reviewer_visal` and `JAKE`, with `197` agreements and `3` explicitly adjudicated disagreements).
- **Pinned experience reference date (`as_of`):** `2026-11-22` (explicitly declared in `manifest.json` as `"experience_reference_date": "2026-11-22"` and documented in `eval/data/synthetic_v1/RUBRIC.md`).

### Preserved Historical Records (Strictly Isolated)

1. **Archived `synthetic-it-roles-v1`:** Preserved completely in `eval/data/archive/synthetic_v1_pre_regeneration_20261122T030727Z/` (43 original files: 5 jobs, 30 profiles, 150 owner-reviewed pairs, original SHA-256 fingerprint `f5724c4c4a3e6d0a7d11fe5316b1d977f897e22541256a4bbec49ddf9ca03b85`, `as_of=2026-10-20`). Quarantined `v1` result files in `eval/data/synthetic_v1/results/quarantined_v1/{dev,test}_latest.json` belong solely to this archived `v1` benchmark and must never be cited for `synthetic-it-roles-v2`.
2. **Legacy exploratory dataset (`eval/data/`):** 3 job postings (`p1`, `p2`, `p3`), 20 anonymized resumes (`cv_01`–`cv_20`), and 60 labels (`legacy-3-posting-20-resume-v1`, `as_of=2026-10-20`). Preserved as a historical exploratory record and must not be reported as a validated benchmark.

---

## Finalized Job-Disjoint Split (`Approach A`) and Limitations

`eval/data/synthetic_v1/split.json` is finalized (`status: "finalized"`, `approved_date: "2026-11-22"`, `split_type: "job_disjoint_shared_cv_pool"`):

- **Development split (`dev` — 2 jobs, 80 pairs):** `synthetic_job_02` (Frontend Developer, `associate`, 7 relevant), `synthetic_job_03` (Data Analyst, `bachelor`, 3 relevant).
- **Held-out test split (`test` — 3 jobs, 120 pairs):** `synthetic_job_01` (Junior Backend Developer, `associate`, 10 relevant), `synthetic_job_04` (IT Support Officer, `high_school`, 4 relevant), `synthetic_job_05` (Junior AI/ML Engineer, `bachelor`, 4 relevant).
- **Excluded historical test job:** `p3`.

**Mandatory scope and research limitations:**

> The same 40 candidate profiles appear in both development and held-out test splits. Therefore, this evaluation measures generalization to unseen job postings within a shared synthetic candidate pool. It does not establish generalization to unseen candidates, real-world resumes, or real hiring populations.

- The development split contains only **two** job postings and the held-out test split contains **three**. Results must always be reported **per job as well as in aggregate**, and no claims of statistical significance or broad real-world generalization may be made.
- All five frozen postings specify `min_years_experience: 1` and omit explicit education-optional levels; `hybrid_v2` evaluates only `required_skills`, `min_years_experience`, `min_education_level`, and semantic similarity (`title + description + required_skills`), ignoring `preferred_skills` and `responsibilities`.
- **Production date-cache caveat:** Benchmark evaluation reads each dataset's pinned `experience_reference_date` (`2026-11-22` for `synthetic-it-roles-v2`, `2026-10-20` fallback for `v1`/legacy). Production scoring (`app/services/scoring_runs.py`) dynamically recomputes `years_of_experience(raw_text, as_of)` against each scoring run's UTC date whenever `raw_text` contains extractable dated experience entries, falling back to upload-time `Resume.parsed_data["years_experience"]` only when `raw_text` yields no extractable dated entries.

---

## Human Reference Judgements, Inter-Rater Agreement & Readiness Gates

- `eval/data/synthetic_v1/RUBRIC.md` defines the finalized blind-review rules across 8 skill-evidence tiers, required vs. preferred skill treatment, academic vs. commercial projects, irrelevant tenure/career changers, `2026-11-22` `Present` / missing-date rules, missing/varied education handling, unsupported summary claims, and exact Schema `2.0` enum definitions (`label`, `confidence`, `review_status`, `disagreement_status`, `adjudication_status`).
- Dual blind human review and adjudication on `synthetic-it-roles-v2` are **complete and frozen**:
  - **Independent reviewers:** `reviewer_visal` (`reviews/reviewer_a.csv`, `200/200` reviewed) and `JAKE` (`reviews/reviewer_b.csv`, `200/200` reviewed).
  - **Inter-rater agreement (`reviews/agreement_report.json`):** `197 / 200` agreements, `3` disagreements, observed agreement `p_o = 0.9850`, Cohen's `kappa = 0.9404`, `PABAK = 0.9700`, positive-class agreement `0.9492`, 2×2 confusion matrix `both_1=28, A1_B0=1, A0_B1=2, both_0=169` (Reviewer A positive rate `29/200 = 0.145`, Reviewer B positive rate `30/200 = 0.150`).
  - **Per-job agreement:** `synthetic_job_01` `38/40` (`p_o=0.950`, `kappa=0.875`); `synthetic_job_02` `40/40` (`p_o=1.000`, `kappa=1.000`); `synthetic_job_03` `40/40` (`p_o=1.000`, `kappa=1.000`); `synthetic_job_04` `39/40` (`p_o=0.975`, `kappa=0.875`); `synthetic_job_05` `40/40` (`p_o=1.000`, `kappa=1.000`).
  - **Disagreement adjudication (`reviews/adjudication.csv`):** All 3 disputed pairs (`(synthetic_job_01, SYN-018)`, `(synthetic_job_01, SYN-036)`, `(synthetic_job_04, SYN-035)`) were explicitly adjudicated against `RUBRIC.md` (`adjudicated_label=0`, `high` confidence) and consolidated into `labels_review_template.csv` (`28` total relevant pairs across the 200 pairs).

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

### 4. Disagreement Adjudication & Readiness Verification

Only after both `reviewer_a.csv` and `reviewer_b.csv` are 100% complete under distinct reviewer identities:

```sh
python -m eval.adjudicate --data-dir eval/data/synthetic_v1 --list-disagreements
python -m eval.adjudicate --data-dir eval/data/synthetic_v1 --adjudicate --adjudicator <ADJUDICATOR_ID>
python -m eval.adjudicate --data-dir eval/data/synthetic_v1 --consolidate --output eval/data/synthetic_v1/labels_review_template.csv
python -m eval.validate --data-dir eval/data/synthetic_v1
```

Once `eval.run --final` executes once, `test_runs.log` records the confirmatory test run and `eval.validate` continues to exit `0` (`STRUCTURE: ready`, `HUMAN REVIEW: complete`, `REVIEW ATTESTATION: confirmed`) while marking `EVALUATION: blocked` against unlogged repeat test-set evaluations unless `--again` is explicitly disclosed.

---

## Evaluation Metrics & Comparison Baselines

For each evaluated posting, `eval.run` (evaluator `v1.2`) compares ranked output from:
- Exact expected random-order baseline (`random (exact expectation)`, closed-form, no sampling);
- Lexical retrieval baselines (`bm25`, `tfidf`);
- Single-signal baselines (`skill_overlap`, `semantic_only`);
- Equal-weight hybrid (`0.25` each across `skills`, `experience`, `education`, `semantic`);
- Production weighted hybrid (`hybrid_v2`, `DEFAULT_WEIGHTS = 0.40 / 0.20 / 0.10 / 0.30`);
- Four single-component ablations (`hybrid_without_skills`, `hybrid_without_experience`, `hybrid_without_education`, `hybrid_without_semantic`).

Report **Precision@3**, **Precision@5**, **Recall@3**, **Recall@5**, **Reciprocal Rank (RR / MRR)**, **NDCG@3**, **NDCG@5**, **Average Precision (AP / MAP)**, **ROC-AUC**, and **exact tie-aware expected metrics** per job and as macro averages. Never tune against held-out test postings (`synthetic_job_01`, `04`, `05`).

---

## Finalized `synthetic-it-roles-v2` Evaluation Results

Artifacts: `eval/data/synthetic_v1/results/v2_dev.json` (`dev`) and `eval/data/synthetic_v1/results/v2_test.json` (`test`, logged in `eval/data/synthetic_v1/test_runs.log`), evaluated at `as_of=2026-11-22` with untouched production `hybrid_v2` weights (`0.40 * skills + 0.20 * experience + 0.10 * education + 0.30 * semantic`).

### 1. Development Split (`synthetic_job_02`: 7 relevant, `P@5` ceiling `1.00`; `synthetic_job_03`: 3 relevant, `P@5` ceiling `0.60`; macro `P@5` ceiling `0.80`)

| Method | `job_02` P@3 | `job_02` P@5 | `job_02` RR | `job_03` P@3 | `job_03` P@5 | `job_03` RR | mean P@3 | mean P@5 | mean R@5 | MRR | NDCG@5 | MAP | ROC-AUC | Ties |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `random (exact expectation)` | 0.17 | 0.17 | 0.38 | 0.07 | 0.07 | 0.22 | 0.12 | 0.12 | 0.12 | 0.30 | 0.14 | 0.20 | 0.50 | 78 |
| `bm25` | 1.00 | 1.00 | 1.00 | 0.67 | 0.60 | 1.00 | 0.83 | 0.80 | 0.86 | 1.00 | 0.94 | 0.82 | 0.97 | 0 |
| `tfidf` | 1.00 | 1.00 | 1.00 | 1.00 | 0.60 | 1.00 | 1.00 | 0.80 | 0.86 | 1.00 | 1.00 | 0.99 | 1.00 | 0 |
| `skill_overlap` *(tie-aware)* | 1.00 | 1.00 | 1.00 | 1.00 *(0.75)* | 0.60 | 1.00 *(0.88)* | 1.00 *(0.88)* | 0.80 | 0.86 | 1.00 *(0.94)* | 1.00 *(0.95)* | 1.00 *(0.92)* | 0.99 | 68 |
| `semantic_only` *(tie-aware)* | 1.00 *(0.80)* | 0.80 | 1.00 *(0.90)* | 1.00 | 0.60 | 1.00 | 1.00 *(0.90)* | 0.70 | 0.79 | 1.00 *(0.95)* | 0.93 *(0.90)* | 0.96 *(0.92)* | 0.99 | 4 |
| `equal_weight_hybrid` | 1.00 | 0.80 | 1.00 | 1.00 | 0.60 | 1.00 | 1.00 | 0.70 | 0.79 | 1.00 | 0.93 | 0.88 | 0.95 | 2 |
| **`hybrid` (`hybrid_v2`)** | **1.00** | **1.00** | **1.00** | **1.00** | **0.60** | **1.00** | **1.00** | **0.80** | **0.86** | **1.00** | **1.00** | **0.99** | **1.00** | **2** |
| `hybrid_without_skills` | 1.00 | 0.80 | 1.00 | 1.00 | 0.60 | 1.00 | 1.00 | 0.70 | 0.79 | 1.00 | 0.93 | 0.86 | 0.94 | 3 |
| `hybrid_without_experience` | 1.00 | 1.00 | 1.00 | 1.00 | 0.60 | 1.00 | 1.00 | 0.80 | 0.86 | 1.00 | 1.00 | 1.00 | 1.00 | 2 |
| `hybrid_without_education` | 1.00 | 1.00 | 1.00 | 1.00 | 0.60 | 1.00 | 1.00 | 0.80 | 0.86 | 1.00 | 1.00 | 0.99 | 1.00 | 3 |
| `hybrid_without_semantic` | 1.00 | 0.80 | 1.00 | 1.00 | 0.60 | 1.00 | 1.00 | 0.70 | 0.79 | 1.00 | 0.93 | 0.97 | 0.99 | 48 |

### 2. Held-Out Confirmatory Test Split (`synthetic_job_01`: 10 relevant, `P@5` ceiling `1.00`; `synthetic_job_04`: 4 relevant, `P@5` ceiling `0.80`; `synthetic_job_05`: 4 relevant, `P@5` ceiling `0.80`; macro `P@5` ceiling `0.87`)

| Method | `job_01` P@3 | `job_01` P@5 | `job_01` RR | `job_04` P@3 | `job_04` P@5 | `job_04` RR | `job_05` P@3 | `job_05` P@5 | `job_05` RR | mean P@3 | mean P@5 | mean R@5 | MRR | NDCG@5 | MAP | ROC-AUC | Ties |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `random (exact expectation)` | 0.25 | 0.25 | 0.47 | 0.10 | 0.10 | 0.26 | 0.10 | 0.10 | 0.26 | 0.15 | 0.15 | 0.12 | 0.33 | 0.16 | 0.22 | 0.50 | 117 |
| `bm25` | 0.67 | 0.80 | 1.00 | 0.67 | 0.60 | 1.00 | 1.00 | 0.80 | 1.00 | 0.78 | 0.73 | 0.72 | 1.00 | 0.88 | 0.89 | 0.97 | 0 |
| `tfidf` | 1.00 | 0.80 | 1.00 | 1.00 | 0.80 | 1.00 | 1.00 | 0.80 | 1.00 | 1.00 | 0.80 | 0.80 | 1.00 | 0.95 | 0.95 | 0.98 | 0 |
| `skill_overlap` *(tie-aware)* | 1.00 | 0.80 | 1.00 | 0.67 | 0.80 | 1.00 | 1.00 | 0.80 | 1.00 | 0.89 *(0.82)* | 0.80 *(0.75)* | 0.80 *(0.72)* | 1.00 *(0.90)* | 0.92 *(0.85)* | 0.91 *(0.87)* | 0.98 | 102 |
| `semantic_only` | 1.00 | 1.00 | 1.00 | 0.67 | 0.80 | 0.50 | 1.00 | 0.60 | 1.00 | 0.89 | 0.80 | 0.75 | 0.83 | 0.86 | 0.86 | 0.99 | 6 |
| `equal_weight_hybrid` | 1.00 | 1.00 | 1.00 | 1.00 | 0.80 | 1.00 | 1.00 | 0.80 | 1.00 | 1.00 | 0.87 | 0.83 | 1.00 | 1.00 | 0.99 | 1.00 | 5 |
| **`hybrid` (`hybrid_v2`)** | **1.00** | **1.00** | **1.00** | **1.00** | **0.80** | **1.00** | **1.00** | **0.80** | **1.00** | **1.00** | **0.87** | **0.83** | **1.00** | **1.00** | **0.99** | **1.00** | **5** |
| `hybrid_without_skills` | 1.00 | 1.00 | 1.00 | 1.00 | 0.80 | 1.00 | 1.00 | 0.80 | 1.00 | 1.00 | 0.87 | 0.83 | 1.00 | 1.00 | 0.99 | 1.00 | 5 |
| `hybrid_without_experience` | 1.00 | 1.00 | 1.00 | 0.67 | 0.80 | 0.50 | 1.00 | 0.80 | 1.00 | 0.89 | 0.87 | 0.83 | 0.83 | 0.92 | 0.88 | 0.99 | 7 |
| `hybrid_without_education` | 1.00 | 1.00 | 1.00 | 1.00 | 0.80 | 1.00 | 1.00 | 0.80 | 1.00 | 1.00 | 0.87 | 0.83 | 1.00 | 1.00 | 0.99 | 1.00 | 5 |
| `hybrid_without_semantic` | 1.00 | 0.80 | 1.00 | 1.00 | 0.80 | 1.00 | 1.00 | 0.80 | 1.00 | 1.00 | 0.80 | 0.80 | 1.00 | 0.96 | 0.98 | 0.99 | 75 |

---

## Explicit Dataset Selection Commands

All evaluation, validation, tuning, inspection, and evidence CLIs **require explicit `--data-dir` selection** and refuse silent fallback to the legacy 60-pair dataset. Run from `backend/`:

```sh
# Validate active v2 benchmark
python -m eval.validate --data-dir eval/data/synthetic_v1

# Explicitly inspect archived synthetic-it-roles-v1 (read-only historical check)
python -m eval.validate --data-dir eval/data/archive/synthetic_v1_pre_regeneration_20261122T030727Z

# Explicitly validate legacy exploratory dataset
python -m eval.validate --data-dir eval/data

# Isolated evaluation unit tests (offline, no database)
python -m pytest -q eval/tests

# Label-free behavioral diagnostics and multi-format parsing parity
python -m eval.diagnostics
python -m eval.e2e_docs

# Inspect dev rankings or reproduce dev split report without overwriting test artifacts
python -m eval.peek --data-dir eval/data/synthetic_v1
python -m eval.run --data-dir eval/data/synthetic_v1 --output /tmp/smart-resume-eval-dev.json
```
