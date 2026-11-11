import assert from "node:assert/strict";
import test from "node:test";

import { formatEducationLabel, getStaleRunNotice, hasUnscoredResumes } from "./scoringRun.js";

test("education evidence formatting tolerates older or incomplete API responses", () => {
  assert.equal(formatEducationLabel("high_school"), "high school");
  assert.equal(formatEducationLabel(undefined), "not available");
  assert.equal(formatEducationLabel(null), "not available");
});

test("a run is stale when more completed resumes exist than it scored", () => {
  const run = { results: [{ resume_id: 1 }, { resume_id: 2 }] };

  assert.equal(hasUnscoredResumes(run, 3), true);
  assert.equal(hasUnscoredResumes(run, 2), false);
  assert.equal(hasUnscoredResumes(run, 1), false);
  assert.equal(hasUnscoredResumes(null, 3), false);
});

test("server-side stale-run responses explain that scoring must be rerun", () => {
  for (const detail of [
    "Job requirements changed. Run scoring again.",
    "Resume skills or content changed. Run scoring again.",
    "Resume list changed. Run scoring again.",
  ]) {
    assert.equal(
      getStaleRunNotice(detail),
      "Job or candidate data changed. Run scoring again to refresh the ranking.",
    );
  }
  assert.equal(getStaleRunNotice("No scoring run yet for this job"), "");
  assert.equal(
    getStaleRunNotice("Scoring method changed. Run scoring again."),
    "Scoring method changed. Run scoring again to refresh the ranking.",
  );
  assert.equal(getStaleRunNotice("Job not found"), "");
});
