import assert from "node:assert/strict";
import test from "node:test";
import {
  createJob,
  deleteJob,
  extractJobSkills,
  getJob,
  getJobQuota,
  listJobs,
  setJobArchived,
  updateJob,
} from "./jobsApi.js";
import { resolveOrganizationHeader } from "./orgContextStore.js";

function createMockClient(handlers = {}) {
  const calls = [];
  const client = {
    async get(url, config) {
      calls.push({ method: "GET", url, config });
      return handlers.get ? handlers.get(url, config) : { data: [] };
    },
    async post(url, body, config) {
      calls.push({ method: "POST", url, body, config });
      return handlers.post ? handlers.post(url, body, config) : { data: {} };
    },
    async put(url, body, config) {
      calls.push({ method: "PUT", url, body, config });
      return handlers.put ? handlers.put(url, body, config) : { data: {} };
    },
    async patch(url, body, config) {
      calls.push({ method: "PATCH", url, body, config });
      return handlers.patch ? handlers.patch(url, body, config) : { data: {} };
    },
    async delete(url, config) {
      calls.push({ method: "DELETE", url, config });
      return handlers.delete ? handlers.delete(url, config) : { data: { deleted: true } };
    },
  };
  return { client, calls };
}

test("listJobs calls GET /jobs/ and returns an array", async () => {
  const sampleJobs = [{ id: 2, title: "Backend Engineer" }, { id: 1, title: "QA Engineer" }];
  const { client, calls } = createMockClient({
    get: async () => ({ data: sampleJobs }),
  });

  const result = await listJobs(client);
  assert.deepEqual(result, sampleJobs);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].method, "GET");
  assert.equal(calls[0].url, "/jobs/");
  assert.equal(resolveOrganizationHeader(calls[0].url, calls[0].config, "7"), "7");
});

test("listJobs falls back to empty array when response payload is not an array", async () => {
  const { client } = createMockClient({
    get: async () => ({ data: null }),
  });
  assert.deepEqual(await listJobs(client), []);
});

test("listJobs auto-paginates when X-Total-Count exceeds first page length", async () => {
  const pages = [
    [{ id: 3, title: "Lead" }, { id: 2, title: "Senior" }],
    [{ id: 1, title: "Junior" }],
  ];
  const { client, calls } = createMockClient({
    get: async (_url, config) => {
      const offset = config?.params?.offset ?? 0;
      const pageIndex = offset === 0 ? 0 : 1;
      return {
        data: pages[pageIndex],
        headers: { "x-total-count": "3" },
      };
    },
  });

  const result = await listJobs(client);
  assert.deepEqual(result.map((j) => j.id), [3, 2, 1]);
  assert.equal(calls.length, 2);
  assert.deepEqual(calls[1].config?.params, { offset: 2, limit: 2 });
});

test("createJob sends POST /jobs/ with full JobCreate payload", async () => {
  const payload = {
    title: "Data Analyst",
    description: "Analyze recruitment metrics.",
    required_skills: ["SQL", "Python"],
    min_years_experience: 2,
    min_education_level: "bachelor",
  };
  const created = { id: 10, organization_id: 7, is_archived: false, ...payload };
  const { client, calls } = createMockClient({
    post: async () => ({ data: created }),
  });

  const result = await createJob(payload, client);
  assert.deepEqual(result, created);
  assert.equal(calls[0].method, "POST");
  assert.equal(calls[0].url, "/jobs/");
  assert.deepEqual(calls[0].body, payload);
});

test("getJob calls GET /jobs/{jobId}", async () => {
  const job = { id: 42, title: "Platform Engineer", is_archived: false };
  const { client, calls } = createMockClient({
    get: async () => ({ data: job }),
  });

  const result = await getJob(42, client);
  assert.deepEqual(result, job);
  assert.equal(calls[0].method, "GET");
  assert.equal(calls[0].url, "/jobs/42");
  assert.equal(resolveOrganizationHeader(calls[0].url, calls[0].config, "7"), "7");
});

test("updateJob sends PUT /jobs/{jobId} with complete payload", async () => {
  const payload = {
    title: "Updated Role",
    description: "Updated full description.",
    required_skills: ["React"],
    min_years_experience: 3,
    min_education_level: "master",
  };
  const { client, calls } = createMockClient({
    put: async () => ({ data: { id: 42, ...payload } }),
  });

  const result = await updateJob("42", payload, client);
  assert.equal(result.id, 42);
  assert.equal(calls[0].method, "PUT");
  assert.equal(calls[0].url, "/jobs/42");
  assert.deepEqual(calls[0].body, payload);
});

test("setJobArchived sends PATCH /jobs/{jobId}/archive with boolean is_archived", async () => {
  const { client, calls } = createMockClient({
    patch: async (_url, body) => ({ data: { id: 42, is_archived: body.is_archived } }),
  });

  const archived = await setJobArchived(42, true, client);
  assert.equal(archived.is_archived, true);
  assert.equal(calls[0].method, "PATCH");
  assert.equal(calls[0].url, "/jobs/42/archive");
  assert.deepEqual(calls[0].body, { is_archived: true });
  assert.equal(resolveOrganizationHeader(calls[0].url, calls[0].config, "7"), "7");

  const unarchived = await setJobArchived(42, false, client);
  assert.equal(unarchived.is_archived, false);
  assert.deepEqual(calls[1].body, { is_archived: false });
});

test("deleteJob calls DELETE /jobs/{jobId} and propagates backend 400/409 errors", async () => {
  const { client, calls } = createMockClient({
    delete: async () => ({ data: { deleted: true } }),
  });
  const ok = await deleteJob(42, client);
  assert.deepEqual(ok, { deleted: true });
  assert.equal(calls[0].method, "DELETE");
  assert.equal(calls[0].url, "/jobs/42");

  const attachedResumesError = {
    response: {
      status: 400,
      data: { detail: "Cannot delete job with 3 resume(s) attached. Delete the resumes first." },
    },
  };
  const { client: failingClient } = createMockClient({
    delete: async () => {
      throw attachedResumesError;
    },
  });

  await assert.rejects(
    () => deleteJob(42, failingClient),
    (err) => err === attachedResumesError,
  );

  const cascade = await deleteJob(42, { deleteResumes: true }, client);
  assert.deepEqual(cascade, { deleted: true });
  assert.equal(calls[1].method, "DELETE");
  assert.equal(calls[1].url, "/jobs/42?delete_resumes=true");
  assert.equal(resolveOrganizationHeader(calls[1].url, calls[1].config, "7"), "7");
});

test("job-scoped endpoints reject invalid job IDs before issuing network calls", async () => {
  const { client, calls } = createMockClient();

  for (const invalidId of [null, undefined, "", "abc", 0, -5, "12/../../admin"]) {
    await assert.rejects(() => getJob(invalidId, client), /Invalid job ID/i);
    await assert.rejects(() => updateJob(invalidId, {}, client), /Invalid job ID/i);
    await assert.rejects(() => setJobArchived(invalidId, true, client), /Invalid job ID/i);
    await assert.rejects(() => deleteJob(invalidId, client), /Invalid job ID/i);
  }
  assert.equal(calls.length, 0);
});

test("extractJobSkills posts POST /jobs/extract-skills with org header and falls back cleanly", async () => {
  const { client, calls } = createMockClient({
    post: async () => ({ data: { skills: ["Python", "FastAPI"] } }),
  });

  const skills = await extractJobSkills(
    { title: "Backend Engineer", description: "Python and FastAPI experience." },
    client,
  );
  assert.deepEqual(skills, ["Python", "FastAPI"]);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].method, "POST");
  assert.equal(calls[0].url, "/jobs/extract-skills");
  assert.deepEqual(calls[0].body, {
    title: "Backend Engineer",
    description: "Python and FastAPI experience.",
  });
  assert.equal(resolveOrganizationHeader(calls[0].url, calls[0].config, "7"), "7");

  const { client: fallbackClient } = createMockClient({
    post: async () => ({ data: { skills: null } }),
  });
  assert.deepEqual(await extractJobSkills({}, fallbackClient), []);
});

test("getJobQuota calls GET /jobs/quota with X-Organization-ID header", async () => {
  const quotaPayload = {
    used_count: 2,
    active_count: 1,
    archived_count: 1,
    max_jobs: 3,
    remaining: 1,
    can_create: true,
  };
  const { client, calls } = createMockClient({
    get: async () => ({ data: quotaPayload }),
  });

  const quota = await getJobQuota(client);
  assert.deepEqual(quota, quotaPayload);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].method, "GET");
  assert.equal(calls[0].url, "/jobs/quota");
  assert.equal(resolveOrganizationHeader(calls[0].url, calls[0].config, "7"), "7");
});
