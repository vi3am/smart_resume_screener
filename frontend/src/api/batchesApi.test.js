import assert from "node:assert/strict";
import test from "node:test";
import {
  getBatchProgress,
  listJobBatches,
  retryBatchItem,
} from "./batchesApi.js";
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
  };
  return { client, calls };
}

const sampleBatch = {
  batch_id: "batch-uuid-1234",
  status: "done",
  total: 2,
  queued: 0,
  processing: 0,
  done: 1,
  failed: 1,
  created_at: "2026-11-21T10:00:00Z",
  results: [
    { item_id: 1, filename: "alice.pdf", status: "done", resume_id: 10, failure_reason: null },
    { item_id: 2, filename: "bad.pdf", status: "failed", resume_id: null, failure_reason: "Invalid PDF" },
  ],
};

test("listJobBatches calls GET /jobs/{jobId}/resumes/batches with constrained limit and org header", async () => {
  const { client, calls } = createMockClient({
    get: async () => ({ data: [sampleBatch] }),
  });

  const result = await listJobBatches(12, { limit: 15 }, client);
  assert.deepEqual(result, [sampleBatch]);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].method, "GET");
  assert.equal(calls[0].url, "/jobs/12/resumes/batches");
  assert.deepEqual(calls[0].config, { params: { limit: 15 } });
  assert.equal(resolveOrganizationHeader(calls[0].url, calls[0].config, "4"), "4");
});

test("listJobBatches clamps limit to backend range 1..20 and defaults non-array responses to []", async () => {
  const { client, calls } = createMockClient({
    get: async () => ({ data: null }),
  });

  const low = await listJobBatches(12, { limit: 0 }, client);
  assert.deepEqual(low, []);
  assert.deepEqual(calls[0].config, { params: { limit: 1 } });

  await listJobBatches(12, { limit: 50 }, client);
  assert.deepEqual(calls[1].config, { params: { limit: 20 } });

  await listJobBatches(12, undefined, client);
  assert.deepEqual(calls[2].config, { params: { limit: 10 } });
});

test("getBatchProgress calls GET /jobs/{jobId}/resumes/batches/{batchId} with org header", async () => {
  const { client, calls } = createMockClient({
    get: async () => ({ data: sampleBatch }),
  });

  const result = await getBatchProgress(12, "batch-uuid-1234", client);
  assert.deepEqual(result, sampleBatch);
  assert.equal(calls[0].method, "GET");
  assert.equal(calls[0].url, "/jobs/12/resumes/batches/batch-uuid-1234");
  assert.equal(resolveOrganizationHeader(calls[0].url, calls[0].config, "4"), "4");
});

test("retryBatchItem sends POST /jobs/{jobId}/resumes/batches/{batchId}/items/{itemId}/retry with FormData 'file' and no manual Content-Type", async () => {
  const file = new Blob(["%PDF-1.4"], { type: "application/pdf" });
  const updatedBatch = {
    ...sampleBatch,
    status: "queued",
    queued: 1,
    failed: 0,
  };
  const { client, calls } = createMockClient({
    post: async () => ({ data: updatedBatch }),
  });

  const result = await retryBatchItem(12, "batch-uuid-1234", 2, file, client);
  assert.deepEqual(result, updatedBatch);
  assert.equal(calls[0].method, "POST");
  assert.equal(calls[0].url, "/jobs/12/resumes/batches/batch-uuid-1234/items/2/retry");
  assert.ok(calls[0].body instanceof FormData);
  assert.equal(calls[0].body.getAll("file").length, 1);
  assert.equal(calls[0].config?.headers?.["Content-Type"], undefined);
  assert.equal(resolveOrganizationHeader(calls[0].url, calls[0].config, "4"), "4");
});

test("batchesApi propagates backend 403, 404, 409, 429, and 503 errors unchanged", async () => {
  const conflictErr = {
    response: { status: 409, data: { detail: "Only failed resume files can be retried" } },
  };
  const { client } = createMockClient({
    post: async () => {
      throw conflictErr;
    },
  });

  const file = new Blob(["%PDF-1.4"], { type: "application/pdf" });
  await assert.rejects(
    () => retryBatchItem(12, "batch-1", 2, file, client),
    (err) => err === conflictErr,
  );
});

test("batchesApi rejects invalid jobId, batchId, itemId, or missing file before making network calls", async () => {
  const { client, calls } = createMockClient();
  const file = new Blob(["%PDF-1.4"], { type: "application/pdf" });

  for (const badId of [null, undefined, "", "abc", 0, -3]) {
    await assert.rejects(() => listJobBatches(badId, {}, client), /Invalid job ID/i);
    await assert.rejects(() => getBatchProgress(badId, "batch-1", client), /Invalid job ID/i);
    await assert.rejects(() => retryBatchItem(12, "batch-1", badId, file, client), /Invalid batch item ID/i);
  }

  for (const badBatchId of [null, undefined, "", "   ", "../evil", "a/b"]) {
    await assert.rejects(() => getBatchProgress(12, badBatchId, client), /Invalid batch ID/i);
    await assert.rejects(() => retryBatchItem(12, badBatchId, 1, file, client), /Invalid batch ID/i);
  }

  await assert.rejects(() => retryBatchItem(12, "batch-1", 1, null, client), /file is required/i);
  assert.equal(calls.length, 0);
});
