# Synthetic Dataset Provenance — `synthetic-it-roles-v2`

- **Active directory:** `backend/eval/data/synthetic_v1/` (preserved path for compatibility)
- **Dataset version:** `synthetic-it-roles-v2` (Schema `2.0`)
- **Generated date / Pinned `as_of`:** `2026-11-22`
- **Parent archive (`v1`):** `backend/eval/data/archive/synthetic_v1_pre_regeneration_20261122T030727Z/` (43 preserved files; original `synthetic-it-roles-v1` SHA-256 fingerprint: `f5724c4c4a3e6d0a7d11fe5316b1d977f897e22541256a4bbec49ddf9ca03b85`)

## Scope and Composition

- **Job postings (`postings.json`):** 5 frozen synthetic English IT job descriptions (`synthetic_job_01` through `synthetic_job_05`; SHA-256 `0606e8c6990adc5ca3639e63e7898595b3d97fe9670fdc149d6fa6f8d88820ef`).
- **Resume profiles (`cvs/SYN-001.txt`–`SYN-040.txt`):** 40 newly authored fictional English `.txt` CVs (12 junior/early-career, 12 mid-level, 8 senior, 8 career-changers/nontraditional paths). No real candidate records or archived `v1` CVs are reused.
- **Pairs (`labels_review_template.csv`):** All 200 `(posting_id, cv_id)` pairs initialized as `review_status="pending"` with zero inherited labels (`inherited_labels_from_v1: false`).
- **Split (`split.json`):** Finalized job-disjoint split (`Approach A`) over the shared 40-CV pool (`dev`: `synthetic_job_02`, `synthetic_job_03`; `test`: `synthetic_job_01`, `synthetic_job_04`, `synthetic_job_05`; historical `p3` excluded).
- **PII verification:** Verified PII-clean via `eval.pii.find_pii()`.

## Limitations

- Measures generalization to unseen fictional job descriptions over a shared 40-profile synthetic pool; does not establish unseen-candidate generalization, real-world hiring accuracy, or fairness.
- Ground-truth labels require two independent blind human reviews (`eval.review_synthetic`), inter-rater agreement (`eval.agreement`), explicit human adjudication (`eval.adjudicate`), frozen consolidation, and owner attestations in `review_status.json`.
