import apiClient from "./client.js";

/**
 * Organization-scoped Resume Batch Monitoring & Retry API client.
 *
 * Confirmed backend routes (backend/app/routers/resume_batch.py, prefix /jobs/{job_id}/resumes):
 * - GET  /jobs/{job_id}/resumes/batches?limit=1..20
 * - GET  /jobs/{job_id}/resumes/batches/{batch_id}
 * - POST /jobs/{job_id}/resumes/batches/{batch_id}/items/{item_id}/retry  (multipart "file")
 *
 * Uses the single shared apiClient so Authorization and X-Organization-ID headers,
 * 401 refresh rotation, and 409 suspension handling work uniformly.
 */

const MIN_BATCH_LIMIT = 1;
const MAX_BATCH_LIMIT = 20;
const DEFAULT_BATCH_LIMIT = 10;

function normalizePositiveInt(value, label) {
  if (value === null || value === undefined) {
    throw new Error(`Invalid ${label}.`);
  }
  const normalized = String(value).trim();
  if (!/^\d+$/.test(normalized) || Number(normalized) <= 0) {
    throw new Error(`Invalid ${label}.`);
  }
  return normalized;
}

function normalizeBatchId(batchId) {
  if (typeof batchId !== "string" && typeof batchId !== "number") {
    throw new Error("Invalid batch ID.");
  }
  const normalized = String(batchId).trim();
  if (
    !normalized
    || normalized.length > 64
    || normalized.includes("/")
    || normalized.includes("\\")
    || normalized.includes("..")
  ) {
    throw new Error("Invalid batch ID.");
  }
  return normalized;
}

function clampBatchLimit(limit) {
  if (limit === null || limit === undefined || limit === "") {
    return DEFAULT_BATCH_LIMIT;
  }
  const parsed = Number.parseInt(String(limit), 10);
  if (!Number.isFinite(parsed)) return DEFAULT_BATCH_LIMIT;
  return Math.min(MAX_BATCH_LIMIT, Math.max(MIN_BATCH_LIMIT, parsed));
}

export async function listJobBatches(jobId, { limit = DEFAULT_BATCH_LIMIT } = {}, client = apiClient) {
  const id = normalizePositiveInt(jobId, "job ID");
  const safeLimit = clampBatchLimit(limit);
  const { data } = await client.get(`/jobs/${id}/resumes/batches`, {
    params: { limit: safeLimit },
  });
  return Array.isArray(data) ? data : [];
}

export async function getBatchProgress(jobId, batchId, client = apiClient) {
  const jId = normalizePositiveInt(jobId, "job ID");
  const bId = normalizeBatchId(batchId);
  const { data } = await client.get(`/jobs/${jId}/resumes/batches/${encodeURIComponent(bId)}`);
  return data;
}

export async function retryBatchItem(jobId, batchId, itemId, file, client = apiClient) {
  const jId = normalizePositiveInt(jobId, "job ID");
  const bId = normalizeBatchId(batchId);
  const iId = normalizePositiveInt(itemId, "batch item ID");

  if (!file) {
    throw new Error("A file is required to retry this batch item.");
  }

  const formData = new FormData();
  formData.append("file", file);

  const { data } = await client.post(
    `/jobs/${jId}/resumes/batches/${encodeURIComponent(bId)}/items/${iId}/retry`,
    formData,
  );
  return data;
}
