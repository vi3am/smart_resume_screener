import apiClient from "./client.js";

/**
 * Organization-scoped Scoring Run API client.
 *
 * Uses the shared apiClient instance so Authorization and X-Organization-ID
 * headers, 401 refresh rotation, and 409 suspension handling work uniformly.
 *
 * Confirmed backend routes (backend/app/routers/scoring.py):
 * - POST /jobs/{job_id}/scoring-runs/         (HTTP 201, synchronous hybrid_v2 run)
 * - GET  /jobs/{job_id}/scoring-runs/latest   (HTTP 200 or 404 when missing/stale)
 */

function normalizeJobId(jobId) {
  if (jobId === null || jobId === undefined) {
    throw new Error("Invalid job ID.");
  }
  const normalized = String(jobId).trim();
  if (!/^\d+$/.test(normalized) || Number(normalized) <= 0) {
    throw new Error("Invalid job ID.");
  }
  return normalized;
}

export async function createScoringRun(jobId, client = apiClient) {
  const id = normalizeJobId(jobId);
  const { data } = await client.post(`/jobs/${id}/scoring-runs/`);
  return data;
}

export async function getLatestScoringRun(jobId, client = apiClient) {
  const id = normalizeJobId(jobId);
  const { data } = await client.get(`/jobs/${id}/scoring-runs/latest`);
  return data;
}
