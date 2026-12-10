import apiClient from "./client.js";

/**
 * Organization-scoped Resume Management API client.
 *
 * Uses the single shared apiClient instance so Authorization and
 * X-Organization-ID headers, 401 refresh rotation, and 409 suspension
 * detection are applied uniformly.
 *
 * Multipart requests intentionally omit any manual Content-Type header so
 * Axios and the browser generate the proper multipart boundary automatically.
 */

function normalizePositiveId(value, label) {
  if (value === null || value === undefined) {
    throw new Error(`Invalid ${label}.`);
  }
  const normalized = String(value).trim();
  if (!/^\d+$/.test(normalized) || Number(normalized) <= 0) {
    throw new Error(`Invalid ${label}.`);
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

export async function listResumes(jobId, client = apiClient) {
  const id = normalizePositiveId(jobId, "job ID");
  const firstResponse = await client.get(`/jobs/${id}/resumes/`);
  const firstPage = Array.isArray(firstResponse?.data) ? firstResponse.data : [];
  const totalCount = readTotalCountHeader(firstResponse);
  if (totalCount === null || totalCount <= firstPage.length || firstPage.length === 0) {
    return firstPage;
  }

  const allItems = [...firstPage];
  const pageSize = firstPage.length;
  for (let page = 1; page < MAX_PAGINATION_PAGES && allItems.length < totalCount; page += 1) {
    const nextResponse = await client.get(`/jobs/${id}/resumes/`, {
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

export async function uploadResume(jobId, file, options = {}, client = apiClient) {
  const id = normalizePositiveId(jobId, "job ID");
  if (!file) {
    throw new Error("A resume file is required.");
  }

  const formData = new FormData();
  formData.append("file", file);

  const config = typeof options?.onUploadProgress === "function"
    ? { onUploadProgress: options.onUploadProgress }
    : undefined;

  const { data } = await client.post(`/jobs/${id}/resumes/`, formData, config);
  return data;
}

export async function uploadResumeBatch(jobId, files, options = {}, client = apiClient) {
  const id = normalizePositiveId(jobId, "job ID");
  const fileList = Array.isArray(files) ? files.filter(Boolean) : [];
  if (fileList.length === 0) {
    throw new Error("At least one file is required for batch upload.");
  }

  const formData = new FormData();
  for (const file of fileList) {
    formData.append("files", file);
  }

  const config = typeof options?.onUploadProgress === "function"
    ? { onUploadProgress: options.onUploadProgress }
    : undefined;

  const { data } = await client.post(`/jobs/${id}/resumes/batch`, formData, config);
  return data;
}

export async function getResumeText(jobId, resumeId, client = apiClient) {
  const jId = normalizePositiveId(jobId, "job ID");
  const rId = normalizePositiveId(resumeId, "resume ID");
  const { data } = await client.get(`/jobs/${jId}/resumes/${rId}/text`);
  return data;
}

export async function updateResumeSkills(jobId, resumeId, skills, client = apiClient) {
  const jId = normalizePositiveId(jobId, "job ID");
  const rId = normalizePositiveId(resumeId, "resume ID");
  const { data } = await client.put(`/jobs/${jId}/resumes/${rId}/skills`, {
    skills: Array.isArray(skills) ? skills : [],
  });
  return data;
}

export async function reparseResume(jobId, resumeId, client = apiClient) {
  const jId = normalizePositiveId(jobId, "job ID");
  const rId = normalizePositiveId(resumeId, "resume ID");
  const { data } = await client.post(`/jobs/${jId}/resumes/${rId}/reparse`, {});
  return data;
}

export async function deleteAllResumes(jobId, client = apiClient) {
  const id = normalizePositiveId(jobId, "job ID");
  const { data } = await client.delete(`/jobs/${id}/resumes/`);
  return data;
}

export async function deleteResume(jobId, resumeId, client = apiClient) {
  const jId = normalizePositiveId(jobId, "job ID");
  const rId = normalizePositiveId(resumeId, "resume ID");
  const { data } = await client.delete(`/jobs/${jId}/resumes/${rId}`);
  return data;
}
