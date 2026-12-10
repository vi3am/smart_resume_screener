import apiClient from "./client.js";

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

export async function listJobDecisions(jobId, client = apiClient) {
  const jId = normalizePositiveId(jobId, "job ID");
  const { data } = await client.get(`/jobs/${jId}/decisions/`);
  return Array.isArray(data) ? data : [];
}

export async function upsertCandidateDecision(
  jobId,
  resumeId,
  { stage, notes = null } = {},
  client = apiClient,
) {
  const jId = normalizePositiveId(jobId, "job ID");
  const rId = normalizePositiveId(resumeId, "resume ID");
  const cleanedNotes =
    typeof notes === "string" ? (notes.trim() || null) : null;
  const { data } = await client.put(`/jobs/${jId}/resumes/${rId}/decision`, {
    stage,
    notes: cleanedNotes,
  });
  return data;
}
