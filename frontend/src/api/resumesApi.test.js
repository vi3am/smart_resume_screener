import assert from "node:assert/strict";
import test from "node:test";
import { resolveOrganizationHeader } from "./orgContextStore.js";
import {
  deleteAllResumes,
  deleteResume,
  getResumeText,
  listResumes,
  reparseResume,
  updateResumeSkills,
  uploadResume,
  uploadResumeBatch,
} from "./resumesApi.js";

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
    async delete(url, config) {
      calls.push({ method: "DELETE", url, config });
      return handlers.delete ? handlers.delete(url, config) : { data: { deleted: true } };
    },
  };
  return { client, calls };
}

test("listResumes calls GET /jobs/{jobId}/resumes/ and attaches org context header", async () => {
  const resumes = [{ id: 1, filename: "alice.pdf", status: "done" }];
  const { client, calls } = createMockClient({
    get: async () => ({ data: resumes }),
  });

  const result = await listResumes(12, client);
  assert.deepEqual(result, resumes);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].method, "GET");
  assert.equal(calls[0].url, "/jobs/12/resumes/");
  assert.equal(resolveOrganizationHeader(calls[0].url, calls[0].config, "5"), "5");
});

test("listResumes falls back to an empty array when payload is not an array", async () => {
  const { client } = createMockClient({
    get: async () => ({ data: null }),
  });
  assert.deepEqual(await listResumes(12, client), []);
});

test("listResumes auto-paginates when X-Total-Count exceeds first page length", async () => {
  const pages = [
    [{ id: 1, filename: "a.pdf" }, { id: 2, filename: "b.pdf" }],
    [{ id: 3, filename: "c.pdf" }],
  ];
  const { client, calls } = createMockClient({
    get: async (_url, config) => {
      const offset = config?.params?.offset ?? 0;
      const pageIndex = offset === 0 ? 0 : 1;
      return {
        data: pages[pageIndex],
        headers: { "X-Total-Count": "3" },
      };
    },
  });

  const result = await listResumes(12, client);
  assert.deepEqual(result.map((r) => r.id), [1, 2, 3]);
  assert.equal(calls.length, 2);
  assert.deepEqual(calls[1].config?.params, { offset: 2, limit: 2 });
});

test("uploadResume sends POST /jobs/{jobId}/resumes/ with FormData field 'file' and no manual Content-Type", async () => {
  const file = new Blob(["%PDF-1.4"], { type: "application/pdf" });
  const queued = { id: 9, job_id: 12, batch_id: "batch-1", filename: "cv.pdf", status: "queued" };
  const onUploadProgress = () => {};
  const { client, calls } = createMockClient({
    post: async () => ({ data: queued }),
  });

  const result = await uploadResume(12, file, { onUploadProgress }, client);
  assert.deepEqual(result, queued);
  assert.equal(calls[0].method, "POST");
  assert.equal(calls[0].url, "/jobs/12/resumes/");
  assert.ok(calls[0].body instanceof FormData);
  assert.equal(calls[0].body.getAll("file").length, 1);
  assert.equal(calls[0].body.getAll("files").length, 0);
  assert.equal(calls[0].config?.headers?.["Content-Type"], undefined);
  assert.equal(calls[0].config?.onUploadProgress, onUploadProgress);
  assert.equal(resolveOrganizationHeader(calls[0].url, calls[0].config, "5"), "5");
});

test("uploadResumeBatch sends POST /jobs/{jobId}/resumes/batch with repeated FormData field 'files'", async () => {
  const fileA = new Blob(["%PDF-1.4 A"], { type: "application/pdf" });
  const fileB = new Blob(["%PDF-1.4 B"], { type: "application/pdf" });
  const batchOut = {
    batch_id: "batch-2",
    status: "queued",
    total: 2,
    queued: 1,
    processing: 0,
    done: 0,
    failed: 1,
    results: [
      { item_id: 1, filename: "a.pdf", status: "queued", resume_id: 10, failure_reason: null },
      { item_id: 2, filename: "b.pdf", status: "failed", resume_id: null, failure_reason: "Duplicate" },
    ],
  };
  const { client, calls } = createMockClient({
    post: async () => ({ data: batchOut }),
  });

  const result = await uploadResumeBatch(12, [fileA, fileB], {}, client);
  assert.deepEqual(result, batchOut);
  assert.equal(calls[0].method, "POST");
  assert.equal(calls[0].url, "/jobs/12/resumes/batch");
  assert.ok(calls[0].body instanceof FormData);
  assert.equal(calls[0].body.getAll("files").length, 2);
  assert.equal(calls[0].body.getAll("file").length, 0);
  assert.equal(calls[0].config?.headers?.["Content-Type"], undefined);
});

test("getResumeText calls GET /jobs/{jobId}/resumes/{resumeId}/text", async () => {
  const textOut = { resume_id: 9, filename: "cv.pdf", text: "Experienced Python engineer." };
  const { client, calls } = createMockClient({
    get: async () => ({ data: textOut }),
  });

  const result = await getResumeText(12, 9, client);
  assert.deepEqual(result, textOut);
  assert.equal(calls[0].method, "GET");
  assert.equal(calls[0].url, "/jobs/12/resumes/9/text");
});

test("updateResumeSkills sends PUT /jobs/{jobId}/resumes/{resumeId}/skills with skills array payload", async () => {
  const updated = {
    id: 9,
    status: "done",
    parsed_data: { skills: ["Python", "SQL"], skills_reviewed: true },
  };
  const { client, calls } = createMockClient({
    put: async () => ({ data: updated }),
  });

  const result = await updateResumeSkills(12, 9, ["Python", "SQL"], client);
  assert.deepEqual(result, updated);
  assert.equal(calls[0].method, "PUT");
  assert.equal(calls[0].url, "/jobs/12/resumes/9/skills");
  assert.deepEqual(calls[0].body, { skills: ["Python", "SQL"] });
});

test("reparseResume sends POST /jobs/{jobId}/resumes/{resumeId}/reparse", async () => {
  const reparsed = { id: 9, status: "done", parsed_data: { name: "Alice" } };
  const { client, calls } = createMockClient({
    post: async () => ({ data: reparsed }),
  });

  const result = await reparseResume(12, 9, client);
  assert.deepEqual(result, reparsed);
  assert.equal(calls[0].method, "POST");
  assert.equal(calls[0].url, "/jobs/12/resumes/9/reparse");
});

test("deleteAllResumes sends DELETE /jobs/{jobId}/resumes/ and propagates backend errors", async () => {
  const { client, calls } = createMockClient({
    delete: async () => ({ data: { deleted: true, deleted_count: 4 } }),
  });
  const ok = await deleteAllResumes(12, client);
  assert.deepEqual(ok, { deleted: true, deleted_count: 4 });
  assert.equal(calls[0].method, "DELETE");
  assert.equal(calls[0].url, "/jobs/12/resumes/");
  assert.equal(resolveOrganizationHeader(calls[0].url, calls[0].config, "5"), "5");

  const backendError = { response: { status: 409, data: { detail: "Organization is suspended" } } };
  const { client: failingClient } = createMockClient({
    delete: async () => {
      throw backendError;
    },
  });
  await assert.rejects(() => deleteAllResumes(12, failingClient), (err) => err === backendError);
});

test("deleteResume sends DELETE /jobs/{jobId}/resumes/{resumeId} and propagates backend errors", async () => {
  const { client, calls } = createMockClient({
    delete: async () => ({ data: { deleted: true } }),
  });
  const ok = await deleteResume(12, 9, client);
  assert.deepEqual(ok, { deleted: true });
  assert.equal(calls[0].method, "DELETE");
  assert.equal(calls[0].url, "/jobs/12/resumes/9");

  const backendError = { response: { status: 409, data: { detail: "Organization is suspended" } } };
  const { client: failingClient } = createMockClient({
    delete: async () => {
      throw backendError;
    },
  });
  await assert.rejects(() => deleteResume(12, 9, failingClient), (err) => err === backendError);
});

test("resume API validates positive jobId, resumeId, and required file arguments before making requests", async () => {
  const { client, calls } = createMockClient();
  const sampleFile = new Blob(["%PDF-1.4"], { type: "application/pdf" });

  for (const invalidId of [null, undefined, "", "abc", 0, -2, "1/2"]) {
    await assert.rejects(() => listResumes(invalidId, client), /Invalid job ID/i);
    await assert.rejects(() => uploadResume(invalidId, sampleFile, {}, client), /Invalid job ID/i);
    await assert.rejects(() => uploadResumeBatch(invalidId, [sampleFile], {}, client), /Invalid job ID/i);
    await assert.rejects(() => deleteAllResumes(invalidId, client), /Invalid job ID/i);
    await assert.rejects(() => getResumeText(12, invalidId, client), /Invalid resume ID/i);
    await assert.rejects(() => updateResumeSkills(12, invalidId, [], client), /Invalid resume ID/i);
    await assert.rejects(() => reparseResume(12, invalidId, client), /Invalid resume ID/i);
    await assert.rejects(() => deleteResume(12, invalidId, client), /Invalid resume ID/i);
  }

  await assert.rejects(() => uploadResume(12, null, {}, client), /file is required/i);
  await assert.rejects(() => uploadResumeBatch(12, [], {}, client), /At least one file/i);
  assert.equal(calls.length, 0);
});
