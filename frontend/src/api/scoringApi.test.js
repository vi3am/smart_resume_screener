import assert from "node:assert/strict";
import test from "node:test";
import { resolveOrganizationHeader } from "./orgContextStore.js";
import {
  createScoringRun,
  getLatestScoringRun,
  getScoringRun,
  getScoringTaskStatus,
  listScoringRuns,
} from "./scoringApi.js";

function createMockClient(handlers = {}) {
  const calls = [];
  const client = {
    async get(url, config) {
      calls.push({ method: "GET", url, config });
      return handlers.get ? handlers.get(url, config) : { data: null };
    },
    async post(url, body, config) {
      calls.push({ method: "POST", url, body, config });
      return handlers.post ? handlers.post(url, body, config) : { data: null };
    },
  };
  return { client, calls };
}

const sampleRun = {
  id: 7,
  job_id: 12,
  method: "hybrid_v2",
  weights: { skills: 0.4, experience: 0.2, education: 0.1, semantic: 0.3 },
  created_at: "2026-11-21T10:00:00Z",
  results: [
    {
      rank: 1,
      resume_id: 101,
      filename: "alice.pdf",
      candidate_name: "Alice Nguyen",
      overall_score: 84.5,
      skills_score: 80,
      experience_score: 100,
      education_score: 100,
      semantic_score: 75,
      matched_skills: ["Python", "SQL"],
      missing_skills: ["Docker"],
      experience_years: 5,
      required_experience_years: 3,
      education_level: "bachelor",
      education_in_progress: null,
      required_education_level: "bachelor",
    },
  ],
};

test("createScoringRun calls POST /jobs/{jobId}/scoring-runs/ with org header and returns hybrid_v2 run", async () => {
  const { client, calls } = createMockClient({
    post: async () => ({ data: sampleRun }),
  });

  const result = await createScoringRun(12, client);
  assert.deepEqual(result, sampleRun);
  assert.equal(result.method, "hybrid_v2");
  assert.equal(calls.length, 1);
  assert.equal(calls[0].method, "POST");
  assert.equal(calls[0].url, "/jobs/12/scoring-runs/");
  assert.equal(calls[0].body, undefined);
  assert.equal(resolveOrganizationHeader(calls[0].url, calls[0].config, "9"), "9");
});

test("getLatestScoringRun calls GET /jobs/{jobId}/scoring-runs/latest with org header", async () => {
  const { client, calls } = createMockClient({
    get: async () => ({ data: sampleRun }),
  });

  const result = await getLatestScoringRun("12", client);
  assert.deepEqual(result, sampleRun);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].method, "GET");
  assert.equal(calls[0].url, "/jobs/12/scoring-runs/latest");
  assert.equal(resolveOrganizationHeader(calls[0].url, calls[0].config, "9"), "9");
});

test("scoringApi propagates backend 400, 403, 404, 409, and 503 errors unchanged", async () => {
  const unavailableError = {
    response: {
      status: 503,
      data: { detail: "Scoring service is temporarily unavailable. Try again later." },
    },
  };
  const staleError = {
    response: {
      status: 404,
      data: { detail: "Resume skills or content changed. Run scoring again." },
    },
  };

  const { client } = createMockClient({
    post: async () => {
      throw unavailableError;
    },
    get: async () => {
      throw staleError;
    },
  });

  await assert.rejects(() => createScoringRun(12, client), (err) => err === unavailableError);
  await assert.rejects(() => getLatestScoringRun(12, client), (err) => err === staleError);
});

test("scoringApi rejects invalid job IDs before issuing network requests", async () => {
  const { client, calls } = createMockClient();

  for (const invalidId of [null, undefined, "", "abc", 0, -4, "12/latest"]) {
    await assert.rejects(() => createScoringRun(invalidId, client), /Invalid job ID/i);
    await assert.rejects(() => getLatestScoringRun(invalidId, client), /Invalid job ID/i);
    await assert.rejects(() => getScoringTaskStatus(invalidId, "scoring-job-1", client), /Invalid job ID/i);
  }
  await assert.rejects(() => getScoringTaskStatus(12, "../bad", client), /Invalid scoring task ID/i);
  assert.equal(calls.length, 0);
});

test("createScoringRun polls async 202 task transitions until done", async () => {
  let pollStep = 0;
  const { client, calls } = createMockClient({
    post: async () => ({
      status: 202,
      data: { task_id: "scoring-job-12", job_id: 12, status: "queued", run: null },
    }),
    get: async () => {
      pollStep += 1;
      if (pollStep === 1) {
        return { data: { task_id: "scoring-job-12", job_id: 12, status: "processing", run: null } };
      }
      return { data: { task_id: "scoring-job-12", job_id: 12, status: "done", run: sampleRun } };
    },
  });

  const observedStatuses = [];
  const result = await createScoringRun(12, client, {
    intervalMs: 1,
    maxAttempts: 5,
    onStatusChange: (status) => observedStatuses.push(status),
  });
  assert.deepEqual(result, sampleRun);
  assert.deepEqual(observedStatuses, ["queued", "processing", "done"]);
  assert.equal(calls.length, 3);
  assert.equal(calls[0].method, "POST");
  assert.equal(calls[1].url, "/jobs/12/scoring-runs/tasks/scoring-job-12");
  assert.equal(calls[2].url, "/jobs/12/scoring-runs/tasks/scoring-job-12");
});

test("createScoringRun propagates async task failures and honors AbortSignal", async () => {
  const { client: failClient } = createMockClient({
    post: async () => ({
      status: 202,
      data: { task_id: "scoring-job-12", job_id: 12, status: "queued", run: null },
    }),
    get: async () => ({
      data: {
        task_id: "scoring-job-12",
        job_id: 12,
        status: "failed",
        detail: "Scoring model unavailable.",
        run: null,
      },
    }),
  });

  await assert.rejects(
    () => createScoringRun(12, failClient, { intervalMs: 1, maxAttempts: 3 }),
    (err) => err?.response?.data?.detail === "Scoring model unavailable.",
  );

  const controller = new AbortController();
  const { client: abortClient } = createMockClient({
    post: async () => ({
      status: 202,
      data: { task_id: "scoring-job-12", job_id: 12, status: "queued", run: null },
    }),
    get: async () => {
      controller.abort();
      return { data: { task_id: "scoring-job-12", job_id: 12, status: "processing", run: null } };
    },
  });

  await assert.rejects(
    () => createScoringRun(12, abortClient, { intervalMs: 50, maxAttempts: 5, signal: controller.signal }),
    (err) => err?.name === "AbortError",
  );
});

test("scoringApi supports custom weights, includeStale, listScoringRuns, and getScoringRun", async () => {
  const customWeights = { skills: 0.55, experience: 0.2, education: 0.05, semantic: 0.2 };
  const summary = {
    id: 7,
    job_id: 12,
    method: "hybrid_v2",
    weights: customWeights,
    resume_count: 3,
    created_at: "2026-11-21T10:00:00Z",
    is_stale: true,
    stale_reason: "Job requirements changed. Run scoring again.",
  };
  const { client, calls } = createMockClient({
    post: async () => ({ data: { ...sampleRun, weights: customWeights } }),
    get: async (url) => {
      if (url === "/jobs/12/scoring-runs/") return { data: [summary] };
      if (url === "/jobs/12/scoring-runs/7") return { data: { ...sampleRun, is_stale: true } };
      return { data: { ...sampleRun, is_stale: true, stale_reason: "Job requirements changed. Run scoring again." } };
    },
  });

  await createScoringRun(12, client, { weights: customWeights });
  assert.deepEqual(calls[0].body, { weights: customWeights });

  const latestStale = await getLatestScoringRun(12, client, { includeStale: true });
  assert.equal(latestStale.is_stale, true);
  assert.deepEqual(calls[1].config?.params, { include_stale: true });

  const history = await listScoringRuns(12, { limit: 10 }, client);
  assert.equal(history.length, 1);
  assert.equal(calls[2].url, "/jobs/12/scoring-runs/");
  assert.deepEqual(calls[2].config?.params, { limit: 10 });

  const single = await getScoringRun(12, 7, client);
  assert.equal(single.id, 7);
  assert.equal(calls[3].url, "/jobs/12/scoring-runs/7");

  const controller = new AbortController();
  await getScoringRun(12, 7, client, { signal: controller.signal });
  assert.equal(calls[4].config?.signal, controller.signal);
});
