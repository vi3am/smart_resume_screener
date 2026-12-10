import assert from "node:assert/strict";
import test from "node:test";

import { filterScoredCandidates } from "./candidateResults.js";

const candidates = [
  {
    resume_id: 1,
    rank: 1,
    candidate_name: "Alex Doe",
    filename: "alex.pdf",
    overall_score: 82,
    skills_score: 75,
    experience_score: 100,
    education_score: 50,
    semantic_score: 80,
    matched_skills: ["Python", "SQL"],
    missing_skills: ["Docker"],
  },
  {
    resume_id: 2,
    rank: 2,
    candidate_name: "Sam Lee",
    filename: "sam.csv",
    overall_score: 48,
    skills_score: 40,
    experience_score: 50,
    education_score: 50,
    semantic_score: 55,
    matched_skills: ["Excel"],
    missing_skills: [],
  },
];

test("candidate filters search names, filenames, and matched skills without matching missing_skills", () => {
  assert.deepEqual(filterScoredCandidates(candidates, "python", "50"), [candidates[0]]);
  assert.deepEqual(filterScoredCandidates(candidates, "SAM", "0"), [candidates[1]]);
  assert.deepEqual(filterScoredCandidates(candidates, "", "75"), [candidates[0]]);
  // "Docker" is only in Alex Doe's missing_skills, so it must NOT match
  assert.deepEqual(filterScoredCandidates(candidates, "docker", "0"), []);
});

test("candidate minimum score filter uses raw unrounded values cleanly", () => {
  const edge = [
    { ...candidates[0], resume_id: 91, overall_score: 74.96 },
    { ...candidates[1], resume_id: 92, overall_score: 75.0 },
  ];
  assert.deepEqual(filterScoredCandidates(edge, "", "75").map((c) => c.resume_id), [92]);
  assert.deepEqual(filterScoredCandidates(edge, "", "74.96").map((c) => c.resume_id), [91, 92]);
  assert.deepEqual(filterScoredCandidates(edge, "", "not-a-number").map((c) => c.resume_id), [91, 92]);
});
