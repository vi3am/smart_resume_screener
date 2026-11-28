import { computeBatchProgress, isBatchActive, normalizeBatch } from "./batchDomain.js";

/**
 * Pure domain helpers for real-time job resume & batch synchronization.
 */

export const LIVE_POLL_INTERVAL_MS = 1500;
export const LIVE_POLL_MAX_BACKOFF_MS = 15000;
export const LIVE_POLL_MAX_CONSECUTIVE_ERRORS = 5;

export function isResumeInFlight(resume) {
  return resume?.status === "queued" || resume?.status === "processing";
}

export function hasInFlightResumes(resumes) {
  return Array.isArray(resumes) && resumes.some(isResumeInFlight);
}

export function hasInFlightBatches(batches) {
  return Array.isArray(batches) && batches.some(isBatchActive);
}

export function hasInFlightJobWork({ resumes, batches } = {}) {
  return hasInFlightResumes(resumes) || hasInFlightBatches(batches);
}

export function upsertResumeItem(resumes, incomingResume) {
  if (incomingResume?.id == null) {
    return resumes;
  }
  const list = Array.isArray(resumes) ? resumes : [];
  const exists = list.some((item) => item?.id === incomingResume.id);
  if (exists) {
    return list.map((item) => (item?.id === incomingResume.id ? incomingResume : item));
  }
  return [...list, incomingResume];
}

export function detectResumeStatusTransitions(prevResumes = [], nextResumes = []) {
  const prevStatusById = new Map();
  if (Array.isArray(prevResumes)) {
    for (const item of prevResumes) {
      if (item?.id != null) {
        prevStatusById.set(item.id, item.status);
      }
    }
  }

  let newlyDone = 0;
  let newlyFailed = 0;
  let statusChanged = 0;

  if (Array.isArray(nextResumes)) {
    for (const item of nextResumes) {
      if (item?.id == null) continue;
      const hasPrev = prevStatusById.has(item.id);
      const prevStatus = hasPrev ? prevStatusById.get(item.id) : undefined;
      if (!hasPrev || prevStatus !== item.status) {
        statusChanged += 1;
        if (item.status === "done") {
          newlyDone += 1;
        } else if (item.status === "failed") {
          newlyFailed += 1;
        }
      }
    }
  }

  return { newlyDone, newlyFailed, statusChanged };
}

export function resolveTrackedUpload(uploadResult, resumes = [], batches = []) {
  if (!uploadResult || typeof uploadResult !== "object") {
    return null;
  }

  if (uploadResult.type === "single") {
    const fallback = uploadResult.resume ?? null;
    if (!fallback) return null;
    const targetId = fallback.id;
    const liveMatch =
      targetId != null && Array.isArray(resumes)
        ? resumes.find((item) => item?.id === targetId)
        : null;
    const liveResume = liveMatch || fallback;
    return {
      type: "single",
      resume: liveResume,
      isActive: isResumeInFlight(liveResume),
    };
  }

  if (uploadResult.type === "batch") {
    const fallback = uploadResult.batch ?? null;
    if (!fallback) return null;
    const targetBatchId = fallback.batch_id;
    const liveMatch =
      targetBatchId && Array.isArray(batches)
        ? batches.find((item) => item?.batch_id === targetBatchId)
        : null;
    const liveBatch = normalizeBatch(liveMatch || fallback);
    return {
      type: "batch",
      batch: liveBatch,
      progress: computeBatchProgress(liveBatch),
      isActive: isBatchActive(liveBatch),
    };
  }

  return null;
}
