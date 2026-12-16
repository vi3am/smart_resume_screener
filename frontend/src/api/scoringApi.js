import apiClient from "./client.js";

/**
 * Organization-scoped Scoring Run API client.
 *
 * Uses the shared apiClient instance so Authorization and X-Organization-ID
 * headers, 401 refresh rotation, and 409 suspension handling work uniformly.
 *
 * Confirmed backend routes (backend/app/routers/scoring.py):
 * - POST /jobs/{job_id}/scoring-runs/                (HTTP 201 sync OR HTTP 202 async task)
 * - GET  /jobs/{job_id}/scoring-runs/tasks/{task_id} (HTTP 200 task status + hydrated run)
 * - GET  /jobs/{job_id}/scoring-runs/latest          (HTTP 200 or 404 when missing/stale)
 */

const DEFAULT_TASK_POLL_INTERVAL_MS = 1200;
const DEFAULT_TASK_POLL_MAX_ATTEMPTS = 150;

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

function normalizeTaskId(taskId) {
  if (taskId === null || taskId === undefined) {
    throw new Error("Invalid scoring task ID.");
  }
  const normalized = String(taskId).trim();
  if (!normalized || !/^[A-Za-z0-9_:-]+$/.test(normalized)) {
    throw new Error("Invalid scoring task ID.");
  }
  return normalized;
}

function createAbortError() {
  const err = new Error("Scoring polling aborted.");
  err.name = "AbortError";
  return err;
}

function sleepWithAbort(ms, signal) {
  if (signal?.aborted) {
    return Promise.reject(createAbortError());
  }
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      if (signal) {
        signal.removeEventListener("abort", onAbort);
      }
      resolve();
    }, ms);
    function onAbort() {
      clearTimeout(timer);
      reject(createAbortError());
    }
    if (signal) {
      signal.addEventListener("abort", onAbort, { once: true });
    }
  });
}

export async function getScoringTaskStatus(jobId, taskId, client = apiClient, options = {}) {
  const id = normalizeJobId(jobId);
  const tid = normalizeTaskId(taskId);
  const config = options?.signal ? { signal: options.signal } : undefined;
  const { data } = await client.get(
    `/jobs/${id}/scoring-runs/tasks/${encodeURIComponent(tid)}`,
    config,
  );
  return data;
}

export async function waitForScoringTask(
  jobId,
  taskId,
  client = apiClient,
  {
    intervalMs = DEFAULT_TASK_POLL_INTERVAL_MS,
    maxAttempts = DEFAULT_TASK_POLL_MAX_ATTEMPTS,
    signal,
    onStatusChange,
  } = {},
) {
  for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
    if (signal?.aborted) {
      throw createAbortError();
    }
    const task = await getScoringTaskStatus(jobId, taskId, client, { signal });
    if (typeof onStatusChange === "function" && task?.status) {
      onStatusChange(task.status, task);
    }
    if (task?.status === "done" && task.run) {
      return task.run;
    }
    if (task?.status === "failed") {
      const error = new Error(task.detail || "Unable to complete candidate screening.");
      error.response = {
        status: 503,
        data: { detail: task.detail || "Unable to complete candidate screening." },
      };
      throw error;
    }
    if (attempt + 1 < maxAttempts) {
      await sleepWithAbort(intervalMs, signal);
    }
  }

  const timeoutError = new Error(
    "Candidate screening is still running in the background. Refresh shortly to view results.",
  );
  timeoutError.response = {
    status: 504,
    data: {
      detail:
        "Candidate screening is still running in the background. Refresh shortly to view results.",
    },
  };
  throw timeoutError;
}

export async function createScoringRun(jobId, client = apiClient, options = {}) {
  const id = normalizeJobId(jobId);
  const config = options?.signal ? { signal: options.signal } : undefined;
  const hasWeights = options?.weights && typeof options.weights === "object";
  const body = hasWeights ? { weights: options.weights } : undefined;
  const response = config
    ? await client.post(`/jobs/${id}/scoring-runs/`, body, config)
    : hasWeights
      ? await client.post(`/jobs/${id}/scoring-runs/`, body)
      : await client.post(`/jobs/${id}/scoring-runs/`);
  const data = response?.data;

  if (data && Array.isArray(data.results)) {
    return data;
  }
  if (data?.task_id && (data.status === "queued" || data.status === "processing")) {
    if (typeof options?.onStatusChange === "function") {
      options.onStatusChange(data.status, data);
    }
    return waitForScoringTask(id, data.task_id, client, options);
  }
  return data;
}

export async function getLatestScoringRun(jobId, client = apiClient, options = {}) {
  const id = normalizeJobId(jobId);
  const config = options?.includeStale ? { params: { include_stale: true } } : undefined;
  const { data } = config
    ? await client.get(`/jobs/${id}/scoring-runs/latest`, config)
    : await client.get(`/jobs/${id}/scoring-runs/latest`);
  return data;
}

export async function listScoringRuns(jobId, { limit = 20 } = {}, client = apiClient) {
  const id = normalizeJobId(jobId);
  const { data } = await client.get(`/jobs/${id}/scoring-runs/`, {
    params: { limit },
  });
  return Array.isArray(data) ? data : [];
}

export async function getScoringRun(jobId, runId, client = apiClient, options = {}) {
  const id = normalizeJobId(jobId);
  const rId = normalizeJobId(runId);
  const config = options?.signal ? { signal: options.signal } : undefined;
  const { data } = config
    ? await client.get(`/jobs/${id}/scoring-runs/${rId}`, config)
    : await client.get(`/jobs/${id}/scoring-runs/${rId}`);
  return data;
}
