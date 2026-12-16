import assert from "node:assert/strict";
import test from "node:test";
import {
  DEFAULT_JOB_FORM_VALUES,
  EDUCATION_LEVEL_OPTIONS,
  JOB_TITLE_MAX_LENGTH,
  addSkillsFromText,
  computeJobMetrics,
  deriveJobQuotaSummary,
  filterJobs,
  formatExperienceRequirement,
  formatJobDate,
  formatJobEducationLabel,
  jobToFormValues,
  normalizeRequiredSkills,
  validateJobForm,
} from "./jobDomain.js";

test("normalizeRequiredSkills trims, drops blanks, and deduplicates case-insensitively preserving first casing", () => {
  const result = normalizeRequiredSkills([
    "  Python  ",
    "",
    "   ",
    "React",
    "python",
    "REACT",
    "PostgreSQL",
    "postgresql ",
  ]);
  assert.deepEqual(result, ["Python", "React", "PostgreSQL"]);
});

test("addSkillsFromText parses comma and newline lists and preserves existing first-seen casing", () => {
  const result = addSkillsFromText(["Python", "FastAPI"], "fastapi, Docker\nSQL, docker");
  assert.deepEqual(result, ["Python", "FastAPI", "Docker", "SQL"]);
});

test("DEFAULT_JOB_FORM_VALUES matches backend JobCreate defaults", () => {
  assert.deepEqual(DEFAULT_JOB_FORM_VALUES, {
    title: "",
    description: "",
    required_skills: [],
    min_years_experience: "0",
    min_education_level: "high_school",
  });
  assert.deepEqual(
    EDUCATION_LEVEL_OPTIONS.map((opt) => opt.value),
    ["high_school", "associate", "bachelor", "master", "phd"],
  );
});

test("validateJobForm accepts valid payload and returns normalized JobCreate structure", () => {
  const result = validateJobForm({
    title: "  Senior Backend Engineer  ",
    description: "  Build resilient Python APIs.  ",
    required_skills: ["Python", "python", " FastAPI "],
    min_years_experience: "5",
    min_education_level: "bachelor",
  });

  assert.equal(result.isValid, true);
  assert.deepEqual(result.errors, {});
  assert.deepEqual(result.payload, {
    title: "Senior Backend Engineer",
    description: "Build resilient Python APIs.",
    required_skills: ["Python", "FastAPI"],
    min_years_experience: 5,
    min_education_level: "bachelor",
  });
});

test("validateJobForm rejects blank title, oversized title, blank description, out-of-range experience, and invalid education", () => {
  const blank = validateJobForm({
    title: "   ",
    description: "  ",
    required_skills: [],
    min_years_experience: "",
    min_education_level: "invalid_degree",
  });
  assert.equal(blank.isValid, false);
  assert.ok(blank.errors.title);
  assert.ok(blank.errors.description);
  assert.ok(blank.errors.min_years_experience);
  assert.ok(blank.errors.min_education_level);

  const tooLongTitle = validateJobForm({
    title: "A".repeat(JOB_TITLE_MAX_LENGTH + 1),
    description: "Valid description",
    required_skills: [],
    min_years_experience: "0",
    min_education_level: "high_school",
  });
  assert.equal(tooLongTitle.isValid, false);
  assert.ok(tooLongTitle.errors.title);

  for (const invalidYears of ["-1", "51", "2.5", "abc"]) {
    const res = validateJobForm({
      title: "Engineer",
      description: "Valid description",
      required_skills: [],
      min_years_experience: invalidYears,
      min_education_level: "high_school",
    });
    assert.equal(res.isValid, false, `Expected invalid years: ${invalidYears}`);
    assert.ok(res.errors.min_years_experience);
  }
});

test("jobToFormValues preserves all JobOut fields without dropping data for PUT edits", () => {
  const form = jobToFormValues({
    id: 14,
    organization_id: 2,
    title: "ML Engineer",
    description: "Own ranking models.",
    required_skills: ["Python", "PyTorch"],
    min_years_experience: 3,
    min_education_level: "master",
    is_archived: false,
    recruiter_id: 9,
    created_at: "2026-11-20T10:00:00Z",
  });

  assert.deepEqual(form, {
    title: "ML Engineer",
    description: "Own ranking models.",
    required_skills: ["Python", "PyTorch"],
    min_years_experience: "3",
    min_education_level: "master",
  });
});

test("filterJobs filters by active/archived/all status and case-insensitive title search", () => {
  const jobs = [
    { id: 3, title: "Frontend Engineer", is_archived: false },
    { id: 2, title: "Backend Python Engineer", is_archived: false },
    { id: 1, title: "Archived Frontend Role", is_archived: true },
  ];

  assert.deepEqual(
    filterJobs(jobs, { status: "active", query: "" }).map((j) => j.id),
    [3, 2],
  );
  assert.deepEqual(
    filterJobs(jobs, { status: "archived", query: "" }).map((j) => j.id),
    [1],
  );
  assert.deepEqual(
    filterJobs(jobs, { status: "all", query: "  frontend " }).map((j) => j.id),
    [3, 1],
  );
  assert.deepEqual(
    filterJobs(jobs, { status: "active", query: "python" }).map((j) => j.id),
    [2],
  );
});

test("computeJobMetrics derives total, active, and archived counts exclusively from loaded jobs", () => {
  assert.deepEqual(computeJobMetrics([]), { total: 0, active: 0, archived: 0 });
  assert.deepEqual(
    computeJobMetrics([
      { id: 1, is_archived: false },
      { id: 2, is_archived: true },
      { id: 3, is_archived: false },
    ]),
    { total: 3, active: 2, archived: 1 },
  );
});

test("formatting helpers render human-readable education, experience, and date labels", () => {
  assert.equal(formatJobEducationLabel("high_school"), "High school");
  assert.equal(formatJobEducationLabel("bachelor"), "Bachelor's degree");
  assert.equal(formatJobEducationLabel("phd"), "PhD / Doctorate");
  assert.equal(formatExperienceRequirement(0), "No minimum");
  assert.equal(formatExperienceRequirement(1), "1+ year");
  assert.equal(formatExperienceRequirement(4), "4+ years");
  assert.equal(formatJobDate("invalid-date"), "—");
  assert.match(formatJobDate("2026-11-21T08:30:00Z"), /2026/);
});

test("deriveJobQuotaSummary uses live server quota and falls back to loaded jobs", () => {
  assert.deepEqual(
    deriveJobQuotaSummary(
      {
        used_count: 3,
        active_count: 2,
        archived_count: 1,
        max_jobs: 3,
        remaining: 0,
        can_create: false,
      },
      [],
      true,
    ),
    {
      usedCount: 3,
      activeCount: 2,
      archivedCount: 1,
      maxJobs: 3,
      remaining: 0,
      isAtLimit: true,
      canCreate: false,
      loaded: true,
    },
  );

  const fallbackWritable = deriveJobQuotaSummary(
    null,
    [{ id: 1, is_archived: false }, { id: 2, is_archived: true }],
    true,
  );
  assert.equal(fallbackWritable.usedCount, 2);
  assert.equal(fallbackWritable.maxJobs, 3);
  assert.equal(fallbackWritable.remaining, 1);
  assert.equal(fallbackWritable.isAtLimit, false);
  assert.equal(fallbackWritable.canCreate, true);
  assert.equal(fallbackWritable.loaded, false);

  const fallbackViewer = deriveJobQuotaSummary(null, [{ id: 1, is_archived: false }], false);
  assert.equal(fallbackViewer.canCreate, false);
});
