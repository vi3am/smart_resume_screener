import assert from "node:assert/strict";
import test from "node:test";
import {
  CANONICAL_WEIGHT_COMPONENTS,
  DEFAULT_SCREENING_FILTERS,
  SUPPORTED_SCORING_METHOD,
  classifyLatestRunError,
  collectAvailableMatchedSkills,
  filterAndSortScoredResults,
  formatScoreValue,
  formatWeightPercent,
  getEligibleResumes,
  getScoreTier,
  getSelectedResults,
  normalizeDraftWeights,
  pruneShortlistSelection,
  resolveDisplayedRunFreshness,
  resolveScoringStaleness,
  sortScoredResults,
  toRawNumericScore,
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

test("filterAndSortScoredResults treats in-progress degree properly under specific level and not_extracted filters", () => {
  const withInProgress = [
    ...fixtureResults,
    {
      rank: 4,
      resume_id: 13,
      filename: "dave.pdf",
      candidate_name: "Dave Le",
      overall_score: 70,
      skills_score: 70,
      experience_score: 70,
      education_score: 70,
      semantic_score: 70,
      matched_skills: ["Python"],
      missing_skills: [],
      experience_years: 1,
      required_experience_years: 2,
      education_level: null,
      education_in_progress: "bachelor",
      required_education_level: "bachelor",
    },
    {
      rank: 5,
      resume_id: 14,
      filename: "eva.pdf",
      candidate_name: "Eva Kim",
      overall_score: 72,
      skills_score: 70,
      experience_score: 75,
      education_score: 80,
      semantic_score: 70,
      matched_skills: ["Python"],
      missing_skills: [],
      experience_years: 1,
      required_experience_years: 2,
      education_level: "associate",
      education_in_progress: "bachelor",
      required_education_level: "bachelor",
    },
  ];

  const notExtracted = filterAndSortScoredResults(withInProgress, {
    ...DEFAULT_SCREENING_FILTERS,
    educationLevel: "not_extracted",
  });
  assert.deepEqual(notExtracted.map((r) => r.resume_id), [12]);

  const bachelors = filterAndSortScoredResults(withInProgress, {
    ...DEFAULT_SCREENING_FILTERS,
    educationLevel: "bachelor",
  });
  assert.deepEqual(bachelors.map((r) => r.resume_id), [11, 13, 14]);

  const associates = filterAndSortScoredResults(withInProgress, {
    ...DEFAULT_SCREENING_FILTERS,
    educationLevel: "associate",
  });
  assert.deepEqual(associates.map((r) => r.resume_id), [14]);
});

test("filterAndSortScoredResults filters by candidate decision stage using decisionsByResumeId", () => {
  const decisionsByResumeId = new Map([
    [10, { resume_id: 10, stage: "shortlisted", notes: "Strong" }],
    [11, { resume_id: 11, stage: "interview", notes: null }],
  ]);

  const shortlisted = filterAndSortScoredResults(
    fixtureResults,
    { ...DEFAULT_SCREENING_FILTERS, stage: "shortlisted" },
    { decisionsByResumeId },
  );
  assert.deepEqual(shortlisted.map((r) => r.resume_id), [10]);

  const unreviewed = filterAndSortScoredResults(
    fixtureResults,
    { ...DEFAULT_SCREENING_FILTERS, stage: "unreviewed" },
    { decisionsByResumeId },
  );
  assert.deepEqual(unreviewed.map((r) => r.resume_id), [12]);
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

test("score and weight formatters preserve precision and match raw score tiers", () => {
  assert.equal(formatScoreValue(84.56), "84.56");
  assert.equal(formatScoreValue(74.96), "74.96");
  assert.equal(formatScoreValue(100), "100.00");
  assert.equal(formatScoreValue(null), "—");
  assert.equal(toRawNumericScore(74.96), 74.96);
  assert.equal(getScoreTier(74.96), "medium");
  assert.equal(getScoreTier(75), "high");
  assert.equal(getScoreTier(49.99), "low");
  assert.equal(getScoreTier(50), "medium");
  assert.equal(formatWeightPercent(0.4), "40%");
  assert.equal(formatWeightPercent(0.1), "10%");
  assert.equal(formatWeightPercent(null), "—");
});

test("normalizeDraftWeights uses largest-remainder rounding summing to exact 100% and preserves 0%", () => {
  const norm1 = normalizeDraftWeights({
    skills: 0.1,
    experience: 0.1,
    education: 0.4,
    semantic: 0,
  });
  const sumPct1 = Math.round((norm1.skills + norm1.experience + norm1.education + norm1.semantic) * 100);
  assert.equal(sumPct1, 100);
  assert.equal(norm1.semantic, 0);
  assert.deepEqual(norm1, { skills: 0.17, experience: 0.17, education: 0.66, semantic: 0 });

  const norm2 = normalizeDraftWeights({
    skills: 0.33,
    experience: 0.33,
    education: 0.33,
    semantic: 0,
  });
  const sumPct2 = Math.round((norm2.skills + norm2.experience + norm2.education + norm2.semantic) * 100);
  assert.equal(sumPct2, 100);
  assert.equal(norm2.semantic, 0);

  const fallback = normalizeDraftWeights({
    skills: 0,
    experience: -0.2,
    education: Number.NaN,
    semantic: 0,
  });
  assert.deepEqual(fallback, { skills: 0.4, experience: 0.2, education: 0.1, semantic: 0.3 });
});

test("CANONICAL_WEIGHT_COMPONENTS follows backend hybrid_v2 formula order", () => {
  assert.deepEqual(
    CANONICAL_WEIGHT_COMPONENTS.map((c) => [c.key, c.defaultPercent]),
    [
      ["skills", 40],
      ["experience", 20],
      ["education", 10],
      ["semantic", 30],
    ],
  );
});

test("resolveDisplayedRunFreshness never reports Up to date when viewing historical runs", () => {
  const latestRun = { id: 10, is_stale: false, results: [{ resume_id: 1 }] };
  const historicalRun = { id: 8, is_stale: true, stale_reason: "Viewing historical scoring run.", results: [{ resume_id: 1 }] };

  const historical = resolveDisplayedRunFreshness({
    displayedRun: historicalRun,
    latestRun,
    latestStaleness: { isStale: false, reason: "" },
  });
  assert.equal(historical.isHistorical, true);
  assert.equal(historical.status, "historical");
  assert.equal(historical.showUpToDate, false);
  assert.equal(historical.isStale, true);

  const currentLatest = resolveDisplayedRunFreshness({
    displayedRun: latestRun,
    latestRun,
    latestStaleness: { isStale: false, reason: "" },
  });
  assert.equal(currentLatest.isHistorical, false);
  assert.equal(currentLatest.status, "current");
  assert.equal(currentLatest.showUpToDate, true);
});
