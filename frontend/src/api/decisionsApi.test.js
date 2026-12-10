import assert from "node:assert/strict";
import test from "node:test";
import { listJobDecisions, upsertCandidateDecision } from "./decisionsApi.js";
import { resolveOrganizationHeader } from "./orgContextStore.js";

function createMockClient(handlers = {}) {
  const calls = [];
  const client = {
    async get(url, config) {
      calls.push({ method: "GET", url, config });
      return handlers.get ? handlers.get(url, config) : { data: [] };
    },
    async put(url, body, config) {
      calls.push({ method: "PUT", url, body, config });
      return handlers.put ? handlers.put(url, body, config) : { data: {} };
    },
  };
  return { client, calls };
}

test("listJobDecisions calls GET /jobs/{jobId}/decisions/ with org header", async () => {
  const decisions = [
    { id: 1, job_id: 12, resume_id: 101, stage: "shortlisted", notes: "Strong SQL" },
  ];
  const { client, calls } = createMockClient({
    get: async () => ({ data: decisions }),
  });

  const res = await listJobDecisions(12, client);
  assert.deepEqual(res, decisions);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].method, "GET");
  assert.equal(calls[0].url, "/jobs/12/decisions/");
  assert.equal(resolveOrganizationHeader(calls[0].url, calls[0].config, "4"), "4");
});

test("upsertCandidateDecision calls PUT /jobs/{jobId}/resumes/{resumeId}/decision and normalizes blank notes", async () => {
  const saved = {
    id: 1,
    job_id: 12,
    resume_id: 101,
    stage: "interview",
    notes: null,
  };
  const { client, calls } = createMockClient({
    put: async () => ({ data: saved }),
  });

  const res = await upsertCandidateDecision(12, 101, { stage: "interview", notes: "   " }, client);
  assert.deepEqual(res, saved);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].method, "PUT");
  assert.equal(calls[0].url, "/jobs/12/resumes/101/decision");
  assert.deepEqual(calls[0].body, { stage: "interview", notes: null });
});

test("decisionsApi validates jobId and resumeId before issuing requests", async () => {
  const { client, calls } = createMockClient();
  for (const bad of [null, "", 0, -1, "abc"]) {
    await assert.rejects(() => listJobDecisions(bad, client), /Invalid job ID/i);
    await assert.rejects(
      () => upsertCandidateDecision(bad, 10, { stage: "shortlisted" }, client),
      /Invalid job ID/i,
    );
    await assert.rejects(
      () => upsertCandidateDecision(12, bad, { stage: "shortlisted" }, client),
      /Invalid resume ID/i,
    );
  }
  assert.equal(calls.length, 0);
});
