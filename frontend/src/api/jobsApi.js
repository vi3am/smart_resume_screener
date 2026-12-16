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

const MAX_PAGINATION_PAGES = 50;

function readTotalCountHeader(response) {
  const raw = response?.headers?.["x-total-count"] ?? response?.headers?.["X-Total-Count"];
  if (raw === null || raw === undefined || raw === "") return null;
  const parsed = Number.parseInt(String(raw), 10);
  return Number.isFinite(parsed) && parsed >= 0 ? parsed : null;
}

export async function listJobs(client = apiClient) {
  const firstResponse = await client.get("/jobs/");
  const firstPage = Array.isArray(firstResponse?.data) ? firstResponse.data : [];
  const totalCount = readTotalCountHeader(firstResponse);
  if (totalCount === null || totalCount <= firstPage.length || firstPage.length === 0) {
    return firstPage;
  }

  const allItems = [...firstPage];
  const pageSize = firstPage.length;
  for (let page = 1; page < MAX_PAGINATION_PAGES && allItems.length < totalCount; page += 1) {
    const nextResponse = await client.get("/jobs/", {
      params: { offset: allItems.length, limit: pageSize },
    });
    const nextPage = Array.isArray(nextResponse?.data) ? nextResponse.data : [];
    if (nextPage.length === 0) {
      break;
    }
    allItems.push(...nextPage);
  }
  return allItems;
}

export async function getJobQuota(client = apiClient) {
  const { data } = await client.get("/jobs/quota");
  return data;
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

export async function deleteJob(jobId, optionsOrClient, maybeClient) {
  const id = normalizeJobId(jobId);
  let options = {};
  let client = apiClient;
  if (maybeClient !== undefined) {
    options = optionsOrClient ?? {};
    client = maybeClient;
  } else if (optionsOrClient && typeof optionsOrClient.delete === "function") {
    client = optionsOrClient;
  } else if (optionsOrClient && typeof optionsOrClient === "object") {
    options = optionsOrClient;
  }

  const query = options.deleteResumes ? "?delete_resumes=true" : "";
  const { data } = await client.delete(`/jobs/${id}${query}`);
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
