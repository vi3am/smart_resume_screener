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

export function formatResumeTransitionMessages(transitions = {}) {
  const newlyDone = Math.max(0, Number(transitions?.newlyDone) || 0);
  const newlyFailed = Math.max(0, Number(transitions?.newlyFailed) || 0);

  const doneMessage =
    newlyDone > 0
      ? newlyDone === 1
        ? "1 resume finished processing."
        : `${newlyDone} resumes finished processing.`
      : "";

  const failedMessage =
    newlyFailed > 0
      ? newlyFailed === 1
        ? "1 resume failed during processing."
        : `${newlyFailed} resumes failed during processing.`
      : "";

  const announcement = [doneMessage, failedMessage].filter(Boolean).join(" ");

  return {
    doneMessage,
    failedMessage,
    announcement,
  };
}

export function resolveTrackedUpload(
  uploadResult,
  resumes = [],
  batches = [],
  deletedResumeIds = null,
  deletedBatchIds = null,
) {
  if (!uploadResult || typeof uploadResult !== "object") {
    return null;
  }

  if (uploadResult.type === "single") {
    const fallback = uploadResult.resume ?? null;
    if (!fallback) return null;
    const targetId = fallback.id;
    if (deletedResumeIds && targetId != null && deletedResumeIds.has(targetId)) {
      return null;
    }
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
    if (deletedBatchIds && targetBatchId && deletedBatchIds.has(targetBatchId)) {
      return null;
    }
    const liveMatch =
      targetBatchId && Array.isArray(batches)
        ? batches.find((item) => item?.batch_id === targetBatchId)
        : null;
    const liveBatch = normalizeBatch(liveMatch || fallback);
    const hasDeleted = deletedResumeIds && deletedResumeIds.size > 0;
    const enrichedBatch = hasDeleted
      ? {
          ...liveBatch,
          results: liveBatch.results.map((item) =>
            item?.resume_id != null && deletedResumeIds.has(item.resume_id)
              ? { ...item, deleted: true }
              : item,
          ),
        }
      : liveBatch;
    if (
      Array.isArray(enrichedBatch.results)
      && enrichedBatch.results.length > 0
      && enrichedBatch.results.every((item) => Boolean(item?.deleted))
    ) {
      return null;
    }
    return {
      type: "batch",
      batch: enrichedBatch,
      progress: computeBatchProgress(enrichedBatch),
      isActive: isBatchActive(enrichedBatch),
    };
  }

  return null;
}
