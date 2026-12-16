import assert from "node:assert/strict";
import test from "node:test";
import {
  buildShortlistCsv,
  buildShortlistCsvFilename,
  sanitizeCsvCell,
} from "./screeningCsv.js";

test("buildShortlistCsv returns empty string for empty selection", () => {
  assert.equal(buildShortlistCsv([]), "");
  assert.equal(buildShortlistCsv(null), "");
});

test("buildShortlistCsv exports only selected results with verified backend columns and handles nulls", () => {
  const selected = [
    {
      rank: 1,
      resume_id: 42,
      candidate_name: "Nguyễn Văn A",
      filename: 'resume, "final".pdf',
      overall_score: 86.25,
      skills_score: 90,
      experience_score: 100,
      education_score: 70,
      semantic_score: 82.5,
      matched_skills: ["Python", "FastAPI"],
      missing_skills: ["Docker"],
      experience_years: 4.5,
      total_experience_years: 6,
      required_experience_years: 3,
      education_level: null,
      education_in_progress: "bachelor",
      required_education_level: "bachelor",
    },
    {
      rank: 2,
      resume_id: 43,
      candidate_name: "Null Exp Candidate",
      filename: "null_exp.pdf",
      overall_score: 70,
      skills_score: 70,
      experience_score: 70,
      education_score: 70,
      semantic_score: 70,
      matched_skills: [],
      missing_skills: [],
      experience_years: null,
      total_experience_years: null,
      required_experience_years: 3,
      education_level: null,
      education_in_progress: null,
      required_education_level: "bachelor",
    },
  ];

  const csv = buildShortlistCsv(selected);
  const lines = csv.split("\r\n");
  assert.equal(lines.length, 3);

  // Header includes real backend fields
  assert.match(lines[0], /"Rank","Resume ID","Candidate","Filename","Overall score"/);
  assert.match(lines[0], /"Relevant experience years","Total experience years","Required experience years"/);
  assert.match(lines[0], /"Education in progress","Required education level"/);

  // Unicode preserved, quotes doubled, commas quoted, null rendered empty
  assert.match(lines[1], /"Nguyễn Văn A"/);
  assert.match(lines[1], /"resume, ""final""\.pdf"/);
  assert.match(lines[1], /"Python; FastAPI"/);
  assert.match(lines[1], /"4\.5","6","3","","bachelor","bachelor"/);
  assert.match(lines[2], /"","","3","","","bachelor"/);
  assert.match(lines[0], /"Stage","Notes","Advisory disclaimer"$/);

  const decisionsByResumeId = new Map([
    [42, { resume_id: 42, stage: "shortlisted", notes: "=cmd|note" }],
  ]);
  const csvWithDecisions = buildShortlistCsv(selected, { decisionsByResumeId });
  const decLines = csvWithDecisions.split("\r\n");
  assert.match(decLines[1], /"shortlisted","'=cmd\|note","Advisory hybrid_v2 match score/);
  assert.match(decLines[2], /"unreviewed","","Advisory hybrid_v2 match score/);
});

test("sanitizeCsvCell protects against spreadsheet formula injection and preserves newlines safely", () => {
  for (const formula of [
    "=SUM(A1:A2)",
    "+1+2",
    "-cmd|'/C calc'!A0",
    "@IMPORTXML()",
    "  =HYPERLINK(\"http://evil\")",
    "\t+2+3",
  ]) {
    const escaped = sanitizeCsvCell(formula);
    assert.ok(escaped.startsWith('"\''), `Expected formula guard for: ${formula}, got ${escaped}`);
  }

  const multiline = sanitizeCsvCell("Line 1\nLine 2\r\nLine \"3\"");
  assert.equal(multiline, '"Line 1\nLine 2\r\nLine ""3"""');
});

test("buildShortlistCsvFilename builds a safe filename with job ID, sanitized title, and date", () => {
  const name = buildShortlistCsvFilename({
    jobId: 12,
    jobTitle: "Senior Backend Engineer (Python / FastAPI)!",
    date: new Date("2026-11-21T10:00:00Z"),
  });
  assert.equal(name, "shortlist-job-12-senior-backend-engineer-python-fastapi-2026-11-21.csv");

  const fallback = buildShortlistCsvFilename({
    jobId: 5,
    jobTitle: "",
    date: new Date("2026-11-21T10:00:00Z"),
  });
  assert.equal(fallback, "shortlist-job-5-2026-11-21.csv");
});
