import assert from "node:assert/strict";
import test from "node:test";
import {
  DEFAULT_SCREENING_FILTERS,
  SUPPORTED_SCORING_METHOD,
  classifyLatestRunError,
  collectAvailableMatchedSkills,
  filterAndSortScoredResults,
  formatScoreValue,
  formatWeightPercent,
  getEligibleResumes,
  getSelectedResults,
  pruneShortlistSelection,
  resolveScoringStaleness,
  sortScoredResults,
  toggleShortlistSelection,
} from "./screeningDomain.js";

const fixtureResults = [
  {
    rank: 1,
    resume_id: 10,
    filename: "alice.pdf",
    candidate_name: "Alice Nguyen",
    overall_score: 88.5,
    skills_score: 90,
    experience_score: 100,
    education_score: 100,
    semantic_score: 75,
    matched_skills: ["Python", "SQL", "FastAPI"],
    missing_skills: ["Docker"],
    experience_years: 5,
    required_experience_years: 3,
    education_level: "master",
    education_in_progress: null,
    required_education_level: "bachelor",
  },
  {
    rank: 2,
    resume_id: 11,
    filename: "bob.pdf",
    candidate_name: "Bob Tran",
    overall_score: 76.0,
    skills_score: 90,
    experience_score: 50,
    education_score: 100,
    semantic_score: 68,
    matched_skills: ["Python", "Docker"],
    missing_skills: ["SQL", "FastAPI"],
    experience_years: 1.5,
    required_experience_years: 3,
    education_level: "bachelor",
    education_in_progress: null,
    required_education_level: "bachelor",
  },
  {
    rank: 3,
    resume_id: 12,
    filename: "carol.docx",
    candidate_name: null,
    overall_score: 62.25,
    skills_score: 50,
    experience_score: 80,
    education_score: 0,
    semantic_score: 84,
    matched_skills: ["SQL"],
    missing_skills: ["Python", "FastAPI", "Docker"],
    experience_years: 2.5,
    required_experience_years: 3,
    education_level: null,
    education_in_progress: null,
    required_education_level: "bachelor",
  },
];

test("getEligibleResumes selects only resumes with status 'done' per backend rule", () => {
  const resumes = [
    { id: 1, status: "done" },
    { id: 2, status: "queued" },
    { id: 3, status: "processing" },
    { id: 4, status: "failed" },
    { id: 5, status: "done" },
  ];
  assert.deepEqual(
    getEligibleResumes(resumes).map((r) => r.id),
    [1, 5],
  );
  assert.equal(SUPPORTED_SCORING_METHOD, "hybrid_v2");
});

test("sortScoredResults preserves backend ranking by default and uses deterministic tie-breakers on component sorts", () => {
  const originalSnapshot = fixtureResults.map((r) => r.resume_id);

  // Default backend rank order preserved
  const byRank = sortScoredResults(fixtureResults, "rank");
  assert.deepEqual(byRank.map((r) => r.resume_id), [10, 11, 12]);

  // Semantic sort moves resume 12 (84) above 10 (75) and 11 (68)
  const bySemantic = sortScoredResults(fixtureResults, "semantic_desc");
  assert.deepEqual(bySemantic.map((r) => r.resume_id), [12, 10, 11]);

  // Skills sort ties between resume 10 (90, rank 1) and resume 11 (90, rank 2) break by official rank
  const bySkills = sortScoredResults(fixtureResults, "skills_desc");
  assert.deepEqual(bySkills.map((r) => r.resume_id), [10, 11, 12]);

  // Missing/null scores always sort to the end safely
  const withMissing = [
    { rank: 1, resume_id: 1, overall_score: null },
    { rank: 2, resume_id: 2, overall_score: 70 },
    { rank: 3, resume_id: 3, overall_score: undefined },
  ];
  assert.deepEqual(
    sortScoredResults(withMissing, "overall_desc").map((r) => r.resume_id),
    [2, 1, 3],
  );

  // Input array is never mutated
  assert.deepEqual(fixtureResults.map((r) => r.resume_id), originalSnapshot);
});

test("filterAndSortScoredResults filters by query, score floor, education, matched skill, and review status without mutating results", () => {
  const reviewedByResumeId = new Map([
    [10, true],
    [11, false],
    [12, false],
  ]);

  // Search + min score
  const q1 = filterAndSortScoredResults(
    fixtureResults,
    { ...DEFAULT_SCREENING_FILTERS, query: "python", minScore: "80" },
    { reviewedByResumeId },
  );
  assert.deepEqual(q1.map((r) => r.resume_id), [10]);

  // Education level filter including not_extracted
  const notExtracted = filterAndSortScoredResults(
    fixtureResults,
    { ...DEFAULT_SCREENING_FILTERS, educationLevel: "not_extracted" },
    { reviewedByResumeId },
  );
  assert.deepEqual(notExtracted.map((r) => r.resume_id), [12]);

  // Matched skill filter
  const dockerMatch = filterAndSortScoredResults(
    fixtureResults,
    { ...DEFAULT_SCREENING_FILTERS, matchedSkill: "Docker" },
    { reviewedByResumeId },
  );
  assert.deepEqual(dockerMatch.map((r) => r.resume_id), [11]);

  // Skills reviewed / unreviewed filter
  const reviewedOnly = filterAndSortScoredResults(
    fixtureResults,
    { ...DEFAULT_SCREENING_FILTERS, skillsReview: "reviewed" },
    { reviewedByResumeId },
  );
  assert.deepEqual(reviewedOnly.map((r) => r.resume_id), [10]);

  const unreviewedOnly = filterAndSortScoredResults(
    fixtureResults,
    { ...DEFAULT_SCREENING_FILTERS, skillsReview: "unreviewed" },
    { reviewedByResumeId },
  );
  assert.deepEqual(unreviewedOnly.map((r) => r.resume_id), [11, 12]);

  // Reset filters restores all rows in backend rank order
  const reset = filterAndSortScoredResults(
    fixtureResults,
    DEFAULT_SCREENING_FILTERS,
    { reviewedByResumeId },
  );
  assert.deepEqual(reset.map((r) => r.resume_id), [10, 11, 12]);
});

test("collectAvailableMatchedSkills extracts sorted unique skills from real results", () => {
  assert.deepEqual(collectAvailableMatchedSkills(fixtureResults), [
    "Docker",
    "FastAPI",
    "Python",
    "SQL",
  ]);
});

test("shortlist selection helpers toggle, prune, and extract selected entries in rank order", () => {
  let selected = new Set();
  selected = toggleShortlistSelection(selected, 12);
  selected = toggleShortlistSelection(selected, 10);
  assert.equal(selected.has(10), true);
  assert.equal(selected.has(12), true);

  // Extract in run order (10 then 12)
  assert.deepEqual(
    getSelectedResults(fixtureResults, selected).map((r) => r.resume_id),
    [10, 12],
  );

  // Deselect 10
  selected = toggleShortlistSelection(selected, 10);
  assert.equal(selected.has(10), false);

  // Prune removes IDs no longer in the latest run
  const withStaleId = new Set([12, 999]);
  const pruned = pruneShortlistSelection(withStaleId, fixtureResults);
  assert.deepEqual([...pruned], [12]);
});

test("classifyLatestRunError distinguishes no_run, stale 404s, and generic errors", () => {
  const noRun = classifyLatestRunError({
    response: { status: 404, data: { detail: "No scoring run yet for this job" } },
  });
  assert.equal(noRun.kind, "no_run");
  assert.equal(noRun.staleNotice, "");

  const stale = classifyLatestRunError({
    response: { status: 404, data: { detail: "Job requirements changed. Run scoring again." } },
  });
  assert.equal(stale.kind, "stale");
  assert.match(stale.staleNotice, /Run scoring again/i);

  const forbidden = classifyLatestRunError({
    response: { status: 403, data: { detail: "Forbidden" } },
  });
  assert.equal(forbidden.kind, "error");
  assert.equal(forbidden.message, "Forbidden");
});

test("resolveScoringStaleness detects server stale notices, local stale flags, and unscored completed resumes", () => {
  assert.equal(
    resolveScoringStaleness({
      run: { results: [{ resume_id: 1 }] },
      completedResumeCount: 1,
      serverStaleNotice: "",
      localStaleFlag: false,
    }).isStale,
    false,
  );

  assert.equal(
    resolveScoringStaleness({
      run: null,
      completedResumeCount: 1,
      serverStaleNotice: "",
      localStaleFlag: true,
    }).isStale,
    false,
  );

  assert.equal(
    resolveScoringStaleness({
      run: null,
      completedResumeCount: 1,
      serverStaleNotice: "Job requirements changed. Run scoring again.",
      localStaleFlag: false,
    }).isStale,
    true,
  );

  assert.equal(
    resolveScoringStaleness({
      run: { results: [{ resume_id: 1 }] },
      completedResumeCount: 1,
      serverStaleNotice: "",
      localStaleFlag: true,
    }).isStale,
    true,
  );

  assert.equal(
    resolveScoringStaleness({
      run: { results: [{ resume_id: 1 }] },
      completedResumeCount: 2,
      serverStaleNotice: "",
      localStaleFlag: false,
    }).isStale,
    true,
  );

  const serverStale = resolveScoringStaleness({
    run: null,
    completedResumeCount: 2,
    serverStaleNotice: "Job or candidate data changed. Run scoring again to refresh the ranking.",
    localStaleFlag: false,
  });
  assert.equal(serverStale.isStale, true);
  assert.match(serverStale.reason, /Run scoring again/i);
});

test("score and weight formatters handle numbers and missing values cleanly", () => {
  assert.equal(formatScoreValue(84.56), "84.6");
  assert.equal(formatScoreValue(100), "100.0");
  assert.equal(formatScoreValue(null), "—");
  assert.equal(formatWeightPercent(0.4), "40%");
  assert.equal(formatWeightPercent(0.1), "10%");
  assert.equal(formatWeightPercent(null), "—");
});
