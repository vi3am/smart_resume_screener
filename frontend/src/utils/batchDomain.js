import { getResumeStatusMeta } from "./resumeDomain.js";
import { canWriteJobs } from "./rolePermissions.js";

/**
 * Pure domain helpers for resume batch monitoring, status presentation,
 * progress calculation, terminal-state detection, and failed-item retry gating.
 *
 * Progress formula:
 *   settled = done + failed
 *   effectiveTotal = max(total, queued + processing + done + failed)
 *   percent = effectiveTotal > 0 ? clamp(round(settled / effectiveTotal * 100), 0, 100) : 0
 */

const ACTIVE_STATUSES = new Set(["queued", "processing"]);
const TERMINAL_STATUSES = new Set(["done", "failed"]);

function nonNegativeInt(value) {
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0) {
    return 0;
  }
  return Math.floor(value);
}

export function normalizeBatchItem(item) {
  if (!item || typeof item !== "object") {
    return {
      item_id: null,
      filename: "unnamed",
      status: "unknown",
      resume_id: null,
      failure_reason: null,
    };
  }

  return {
    item_id: item.item_id ?? null,
    filename: typeof item.filename === "string" && item.filename.trim() ? item.filename : "unnamed",
    status: typeof item.status === "string" && item.status.trim() ? item.status : "unknown",
    resume_id: item.resume_id ?? null,
    failure_reason:
      typeof item.failure_reason === "string" && item.failure_reason.trim()
        ? item.failure_reason.trim()
        : null,
  };
}

export function normalizeBatch(batch) {
  if (!batch || typeof batch !== "object") {
    return {
      batch_id: "",
      status: "unknown",
      total: 0,
      queued: 0,
      processing: 0,
      done: 0,
      failed: 0,
      created_at: null,
      results: [],
    };
  }

  const results = Array.isArray(batch.results)
    ? batch.results.map(normalizeBatchItem)
    : [];

  return {
    batch_id: typeof batch.batch_id === "string" ? batch.batch_id : String(batch.batch_id ?? ""),
    status: typeof batch.status === "string" && batch.status.trim() ? batch.status : "unknown",
    total: nonNegativeInt(batch.total),
    queued: nonNegativeInt(batch.queued),
    processing: nonNegativeInt(batch.processing),
    done: nonNegativeInt(batch.done),
    failed: nonNegativeInt(batch.failed),
    created_at: typeof batch.created_at === "string" ? batch.created_at : null,
    results,
  };
}

export function isBatchActive(batch) {
  if (!batch || typeof batch !== "object") return false;
  const normalized = normalizeBatch(batch);
  if (normalized.queued > 0 || normalized.processing > 0) return true;
  return ACTIVE_STATUSES.has(normalized.status);
}

export function isBatchTerminal(batch) {
  if (!batch || typeof batch !== "object") return false;
  const normalized = normalizeBatch(batch);
  if (normalized.queued > 0 || normalized.processing > 0) return false;
  return TERMINAL_STATUSES.has(normalized.status);
}

export function isBatchPartialSuccess(batch) {
  if (!batch || typeof batch !== "object") return false;
  const normalized = normalizeBatch(batch);
  return isBatchTerminal(normalized) && normalized.done > 0 && normalized.failed > 0;
}

export function computeBatchProgress(batch) {
  const normalized = normalizeBatch(batch);
  const sumOfStates =
    normalized.queued + normalized.processing + normalized.done + normalized.failed;
  const effectiveTotal = Math.max(normalized.total, sumOfStates);
  const settled = normalized.done + normalized.failed;

  if (effectiveTotal <= 0) {
    return { settled: 0, effectiveTotal: 0, percent: 0 };
  }

  const percent = Math.min(100, Math.max(0, Math.round((settled / effectiveTotal) * 100)));
  return {
    settled: Math.min(settled, effectiveTotal),
    effectiveTotal,
    percent,
  };
}

export function getBatchStatusMeta(batch) {
  const normalized = normalizeBatch(batch);

  if (isBatchPartialSuccess(normalized)) {
    return {
      label: "Completed with failures",
      variant: "warning",
      description: `${normalized.done} file(s) completed and ${normalized.failed} file(s) failed.`,
    };
  }

  if (normalized.status === "queued") {
    return {
      label: "Queued",
      variant: "info",
      description: "Batch is waiting for background processing workers.",
    };
  }

  if (normalized.status === "processing") {
    return {
      label: "Processing",
      variant: "warning",
      description: "Background workers are extracting text and candidate fields.",
    };
  }

  if (normalized.status === "done") {
    return {
      label: "Completed",
      variant: "success",
      description: "All files in this batch finished processing.",
    };
  }

  if (normalized.status === "failed") {
    return {
      label: "Failed",
      variant: "danger",
      description: "No files in this batch completed processing.",
    };
  }

  return {
    label: normalized.status || "Unknown",
    variant: "neutral",
    description: "Unrecognized batch status reported by the server.",
  };
}

export function getBatchItemStatusMeta(status) {
  return getResumeStatusMeta(status);
}

export function isBatchItemRetryable(item, orgContext) {
  if (!item || typeof item !== "object") return false;
  return item.status === "failed" && canWriteJobs(orgContext);
}

export function didBatchAddCompletedWork(previousBatch, nextBatch) {
  if (!previousBatch || !nextBatch) return false;
  return nonNegativeInt(nextBatch.done) > nonNegativeInt(previousBatch.done);
}

export function formatShortBatchId(batchId) {
  if (typeof batchId !== "string" || !batchId.trim()) return "—";
  const clean = batchId.trim();
  return clean.length > 8 ? clean.slice(0, 8) : clean;
}
