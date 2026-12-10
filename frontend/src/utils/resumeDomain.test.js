import assert from "node:assert/strict";
import test from "node:test";
import {
  MAX_RESUME_SKILLS,
  MAX_RESUME_SKILL_LENGTH,
  formatResumeEducation,
  formatResumeExperience,
  getResumeActionPermissions,
  getResumeStatusMeta,
  hasParseWarnings,
  parseResumeDataSafe,
  shouldMarkScoringStaleAfterBatchUpload,
  validateResumeSkills,
} from "./resumeDomain.js";

test("getResumeStatusMeta maps all four backend statuses without inventing new ones", () => {
  assert.equal(getResumeStatusMeta("queued").label, "Queued");
  assert.equal(getResumeStatusMeta("processing").label, "Processing");
  assert.equal(getResumeStatusMeta("done").label, "Completed");
  assert.equal(getResumeStatusMeta("failed").label, "Failed");
  assert.equal(getResumeStatusMeta("unknown").variant, "neutral");
});

test("parseResumeDataSafe handles null, malformed strings, and partial parsed_data objects", () => {
  const empty = parseResumeDataSafe(null);
  assert.equal(empty.hasParsedObject, false);
  assert.deepEqual(empty.skills, []);
  assert.equal(empty.skills_reviewed, false);

  const malformed = parseResumeDataSafe("{not-json");
  assert.equal(malformed.hasParsedObject, false);

  const valid = parseResumeDataSafe({
    name: "Jane Doe",
    email: "jane@example.com",
    phone: null,
    skills: ["Python", "SQL"],
    skills_reviewed: true,
    years_experience: 4.5,
    education_level: "bachelor",
    education_in_progress: "master",
  });
  assert.equal(valid.hasParsedObject, true);
  assert.equal(valid.name, "Jane Doe");
  assert.deepEqual(valid.skills, ["Python", "SQL"]);
  assert.equal(valid.skills_reviewed, true);
  assert.equal(valid.years_experience, 4.5);
  assert.equal(valid.education_in_progress, "master");
});

test("validateResumeSkills enforces 50-skill and 80-character backend limits", () => {
  const valid = validateResumeSkills([" Python ", "python", "FastAPI"]);
  assert.equal(valid.isValid, true);
  assert.deepEqual(valid.skills, ["Python", "FastAPI"]);

  const tooMany = validateResumeSkills(
    Array.from({ length: MAX_RESUME_SKILLS + 1 }, (_, idx) => `Skill ${idx}`),
  );
  assert.equal(tooMany.isValid, false);
  assert.match(tooMany.error, /50/);

  const tooLong = validateResumeSkills(["A".repeat(MAX_RESUME_SKILL_LENGTH + 1)]);
  assert.equal(tooLong.isValid, false);
  assert.match(tooLong.error, /80/);

  const blankItem = validateResumeSkills(["Python", "   "]);
  assert.equal(blankItem.isValid, false);
  assert.match(blankItem.error, /blank/i);
});

test("getResumeActionPermissions enforces role, suspension, and resume status rules", () => {
  const doneResume = {
    id: 1,
    status: "done",
    parsed_data: { name: "Alice", skills: ["Python"] },
  };
  const queuedResume = { id: 2, status: "queued", parsed_data: null };
  const doneWithoutParsed = { id: 3, status: "done", parsed_data: null };

  const recruiterCtx = {
    activeOrganization: { id: 1, role: "recruiter" },
    activeRole: "recruiter",
    isActiveOrgSuspended: false,
  };
  const viewerCtx = {
    activeOrganization: { id: 1, role: "viewer" },
    activeRole: "viewer",
    isActiveOrgSuspended: false,
  };
  const suspendedOwnerCtx = {
    activeOrganization: { id: 1, role: "owner" },
    activeRole: "owner",
    isActiveOrgSuspended: true,
  };

  assert.deepEqual(getResumeActionPermissions(doneResume, recruiterCtx), {
    canViewDetails: true,
    canViewText: true,
    canEditSkills: true,
    canReparse: true,
    canDelete: true,
  });

  assert.deepEqual(getResumeActionPermissions(queuedResume, recruiterCtx), {
    canViewDetails: true,
    canViewText: false,
    canEditSkills: false,
    canReparse: false,
    canDelete: true,
  });

  assert.equal(getResumeActionPermissions(doneWithoutParsed, recruiterCtx).canEditSkills, false);
  assert.equal(getResumeActionPermissions(doneWithoutParsed, recruiterCtx).canReparse, true);

  assert.deepEqual(getResumeActionPermissions(doneResume, viewerCtx), {
    canViewDetails: true,
    canViewText: true,
    canEditSkills: false,
    canReparse: false,
    canDelete: false,
  });

  assert.deepEqual(getResumeActionPermissions(doneResume, suspendedOwnerCtx), {
    canViewDetails: true,
    canViewText: true,
    canEditSkills: false,
    canReparse: false,
    canDelete: false,
  });
});

test("shouldMarkScoringStaleAfterBatchUpload returns true only when at least one file was accepted", () => {
  assert.equal(
    shouldMarkScoringStaleAfterBatchUpload({ total: 2, queued: 1, processing: 0, done: 0, failed: 1 }),
    true,
  );
  assert.equal(
    shouldMarkScoringStaleAfterBatchUpload({ total: 2, queued: 0, processing: 0, done: 0, failed: 2 }),
    false,
  );
  assert.equal(shouldMarkScoringStaleAfterBatchUpload(null), false);
});

test("experience and education formatters handle floats, nulls, and in-progress degrees", () => {
  assert.equal(formatResumeExperience(null), "Not extracted");
  assert.equal(formatResumeExperience(0), "0 years");
  assert.equal(formatResumeExperience(1), "1 year");
  assert.equal(formatResumeExperience(3.5), "3.5 years");

  assert.equal(formatResumeEducation(null, null), "Not extracted");
  assert.equal(formatResumeEducation("bachelor", null), "Bachelor's degree");
  assert.equal(
    formatResumeEducation("bachelor", "master"),
    "Bachelor's degree (Master's degree in progress)",
  );
  assert.equal(
    formatResumeEducation(null, "bachelor"),
    "Bachelor's degree (in progress)",
  );
});

test("parseResumeDataSafe and hasParseWarnings handle missing, malformed, and valid warnings", () => {
  assert.deepEqual(parseResumeDataSafe(null).parse_warnings, []);
  assert.deepEqual(parseResumeDataSafe({ parse_warnings: "not-a-list" }).parse_warnings, []);
  assert.deepEqual(
    parseResumeDataSafe({ parse_warnings: ["", "  ", 42, " Check layout "] }).parse_warnings,
    ["Check layout"],
  );

  const warnedParsed = parseResumeDataSafe({ parse_warnings: ["No skills extracted."] });
  assert.equal(hasParseWarnings({ status: "done" }, warnedParsed), true);
  assert.equal(hasParseWarnings({ status: "processing" }, warnedParsed), false);
  assert.equal(hasParseWarnings({ status: "failed" }, warnedParsed), false);
  assert.equal(hasParseWarnings({ status: "done" }, parseResumeDataSafe({})), false);
});
