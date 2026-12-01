import apiClient from "./client.js";

/**
 * Organization-scoped Job Management API client.
 *
 * Uses the shared apiClient instance so Authorization and X-Organization-ID
 * headers, 401 refresh rotation, and 409 suspension detection are handled
 * consistently across the application.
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

export async function listJobs(client = apiClient) {
  const { data } = await client.get("/jobs/");
  return Array.isArray(data) ? data : [];
}

export async function createJob(payload, client = apiClient) {
  const { data } = await client.post("/jobs/", payload);
  return data;
}

export async function getJob(jobId, client = apiClient) {
  const id = normalizeJobId(jobId);
  const { data } = await client.get(`/jobs/${id}`);
  return data;
}

export async function updateJob(jobId, payload, client = apiClient) {
  const id = normalizeJobId(jobId);
  const { data } = await client.put(`/jobs/${id}`, payload);
  return data;
}

export async function setJobArchived(jobId, isArchived, client = apiClient) {
  const id = normalizeJobId(jobId);
  const { data } = await client.patch(`/jobs/${id}/archive`, {
    is_archived: Boolean(isArchived),
  });
  return data;
}

export async function deleteJob(jobId, client = apiClient) {
  const id = normalizeJobId(jobId);
  const { data } = await client.delete(`/jobs/${id}`);
  return data;
}

export async function extractJobSkills(
  { title = "", description = "" } = {},
  client = apiClient,
) {
  const { data } = await client.post("/jobs/extract-skills", {
    title: typeof title === "string" ? title : "",
    description: typeof description === "string" ? description : "",
  });
  return Array.isArray(data?.skills) ? data.skills : [];
}
