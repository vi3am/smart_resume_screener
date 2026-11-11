# Phase 4 — AI Scoring Reliability and Explainability Report

## Result

**Phase 4 is complete.** The existing hybrid scorer and model were retained, and the documented weights were not changed. Fixes address long-input token truncation, score bounds, method freshness, and missing explanations for structured evidence.

## Existing scoring architecture and flow

1. Resume processing extracts text and parsed fields. The skill dictionary normalizes known aliases (for example, `JS` to `JavaScript`) and matches whole terms rather than substrings. Recruiters can review the parsed skill list.
2. A scoring run selects completed resumes for a job. Required skills are matched against reviewed parsed skills when present, otherwise against deterministic extraction from resume text.
3. Experience is computed from dated ranges when no parsed years field is available. A missing years value is treated as zero. Education is detected from the education section; a missing level is treated as no completed level.
4. Semantic scoring compares job title, description, and required skills with resume section chunks using the existing `all-MiniLM-L6-v2` sentence-transformer. It uses the mean of the best three available resume chunk similarities and maps cosine similarity 0.05–0.60 to a 0–100 score.
5. The run persists its method, weights, resume count, component and overall scores, and matched/missing required skills. Results are ranked by overall score, with resume ID as a stable tie-breaker.
6. The latest-run API checks method version, job update time, completed-resume update time, and scored/current resume counts. Archive changes preserve the job requirement timestamp, so archiving alone does not stale a run.

The hybrid formula remains:

`0.40 × skills + 0.20 × experience + 0.10 × education + 0.30 × semantic`

Each component and the overall score is a percentage from 0 to 100. With no required skills, the skill component is 100. Experience meets the requirement at 100 and is capped there; a zero-year requirement scores 100. Education at or above the completed requirement scores 100; an in-progress qualifying degree gets at least 70, and lower or missing levels scale by education rank.

The legacy `/jobs/{job_id}/resumes/rankings` route is separate: it returns semantic-only scores against the job description and omits structured skills, experience, and education. Its response documentation says so. It remains available for compatibility, and its cosine percentage is now bounded to 0–100.

## Problems found and fixes

- **Long-input truncation — fixed.** Previous chunks were limited by line count only; a long line or job description could exceed the model’s 256-token limit and be silently truncated. Semantic inputs are now split using the actual model tokenizer into content chunks of at most 254 tokens (the model reserves two special tokens). Long job text is embedded in chunks and combined into a normalized mean query vector; resume section chunks are all considered before the existing best-three aggregation. A long-input test verifies that the tail content reaches the embedder.
- **Unbounded component values — fixed.** Negative parsed experience could produce a negative component. Non-finite experience values now raise a clear validation error; finite negative values clamp to zero; experience scores remain within 0–100. Semantic embeddings are checked for shape and finite values, semantic output is bounded, and legacy cosine percentages are clamped.
- **Scoring method freshness — fixed.** The updated semantic behavior is tagged `hybrid_v2`. The latest-run endpoint marks older method versions stale and asks for a new run so old results are not presented with explanations for the new behavior. Existing score rows are retained.
- **Incomplete score explanations — improved.** Scored results now include detected experience and education evidence plus job requirements. The expanded frontend breakdown shows matched/missing skills, evidence behind experience and education, semantic normalization, each component’s weight, and the per-candidate weighted arithmetic. The frontend also tolerates missing optional evidence fields so a backend still serving the older response shape cannot crash the breakdown.
- **Repeatability and date handling — improved.** Experience extraction uses the scoring run’s recorded creation date as its `as_of` date rather than the process’s current date. Identical inputs within a run date use the same scoring basis. Repeated runs retain distinct IDs/timestamps and the same method and weights.
- **Existing freshness behavior verified.** Job requirement edits and resume skill/content edits stale previous results. Archiving does not; the archive test fixture now uses the current scorer version.

No database migration was necessary. The response schema additions are additive. The 40/20/10/30 weights and sentence-transformer architecture remain unchanged.

## Explainability and limitations

Recruiters can see which required skills matched or were missing and which extracted experience/education values were compared with the job requirements. The UI shows the weighted calculation for each candidate. When no experience or education evidence was extracted, the UI explicitly says how the scorer treated it.

The semantic score is a normalized text-similarity measure. It does not verify that a candidate has a skill, prove competence, measure job performance, or establish fairness. The skill dictionary and field extraction can miss aliases, context, or nonstandard resume formatting. There is no labeled evaluation corpus in this project to set a defensible semantic cutoff or establish ranking accuracy. A small synthetic local-model smoke check ranked a clearly related example above an unrelated example; this is only a sanity check and not an evaluation of real candidates.

The `hybrid_v2` method tag versions scoring behavior, but the exact model weight revision, tokenizer artifact hash, and parsed-field evidence are not stored as snapshots in each scoring run. Runs store scores, matched/missing skills, method, weights, and run time. The response derives explanation evidence from the current resume and job; the freshness checks ensure those current values still match the latest run before returning it. A future model, dictionary, or formula change should receive a new method tag and scoring rerun.

The top-three resume-chunk aggregation intentionally emphasizes the best matching sections; other chunks are tokenized and embedded but do not contribute when they are outside the top three. Scores should be used as a screening aid alongside human review.

## Tests and checks

All backend test commands loaded private `backend/.env.test` without printing values and validated that the PostgreSQL database target was exactly `resume_screener_test`. `DATABASE_URL` and `TEST_DATABASE_URL` were both set to that test-only URL for pytest.

| Command / check | Result |
|---|---|
| `./.venv/bin/python -m pytest -q tests/test_scoring.py` | **24 passed** |
| Focused scoring/API/archive tests (`test_scoring.py`, `test_api_routes.py`, `test_job_archive.py`) | **31 passed**, 5 deselected |
| `./.venv/bin/python -m pytest -q --tb=no` | **159 passed**, 11 warnings |
| `npm test` | **6 passed** |
| `npm run lint` | Passed |
| `npm run build` | Passed |
| `git diff --check` | Passed |

The first complete backend run exposed one stale test fixture still labeled `hybrid_v1`. The fixture was updated to `hybrid_v2`, and the complete suite passed on rerun. The 11 pytest warnings are existing Starlette/httpx and Pydantic deprecations, including per-request cookie deprecation warnings.

The local model smoke check confirmed `max_seq_length=256`, used a 254-token content budget, observed both query and resume chunks at or below that budget, and produced a bounded score for a long synthetic input. No real resume data was used.

The frontend test script covers utility modules; the React score breakdown was also reviewed and passed lint/build, but there is no component interaction test for it. No backend lint or type-check configuration was found.

## Files changed for Phase 4

- `backend/app/services/scoring.py` — bounded experience scoring and tokenizer-aware semantic chunks for job and resume text.
- `backend/app/services/matcher.py` — bounded legacy semantic score.
- `backend/app/services/scoring_runs.py` — `hybrid_v2`, run-date experience basis, and score evidence fields.
- `backend/app/routers/scoring.py` — stale detection for prior scorer versions.
- `backend/app/schemas/scoring.py` — additive evidence fields in score results.
- `backend/tests/test_scoring.py` — bounds, missing fields, aliases/semantic, token-safe long input, repeatability, and legacy bounds.
- `backend/tests/test_api_routes.py` — run evidence, repeatability, and old-method stale behavior.
- `backend/tests/test_job_archive.py` — archive fixture updated to current scoring method version.
- `frontend/src/components/ScoringPanel.jsx` — readable per-candidate score explanation and weighted calculation.
- `frontend/src/index.css` — score explanation styling.
- `frontend/src/utils/scoringRun.js` and `frontend/src/utils/scoringRun.test.js` — stale notice for scoring method changes.
- `PHASE_4_AI_SCORING_REPORT.md` — this report.

Earlier uncommitted Phase 1–3 work remains in the working tree. No commit was created.
