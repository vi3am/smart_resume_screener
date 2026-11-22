import assert from "node:assert/strict";
import test from "node:test";
import {
  computeBatchProgress,
  didBatchAddCompletedWork,
  formatShortBatchId,
  getBatchItemStatusMeta,
  getBatchStatusMeta,
  isBatchActive,
  isBatchItemRetryable,
  isBatchPartialSuccess,
  isBatchTerminal,
  normalizeBatch,
} from "./batchDomain.js";

test("normalizeBatch safely handles missing, null, and negative fields", () => {
  const normalized = normalizeBatch({
    batch_id: "b-1",
    status: "queued",
    total: -5,
    queued: null,
    processing: undefined,
    done: "not-a-number",
    failed: 1,
    results: null,
  });

  assert.equal(normalized.batch_id, "b-1");
  assert.equal(normalized.total, 0);
  assert.equal(normalized.queued, 0);
  assert.equal(normalized.processing, 0);
  assert.equal(normalized.done, 0);
  assert.equal(normalized.failed, 1);
  assert.deepEqual(normalized.results, []);
});

test("distinguishes active, terminal success, partial success, terminal failure, and unknown batch statuses", () => {
  const queued = { status: "queued", total: 3, queued: 3, processing: 0, done: 0, failed: 0 };
  const processing = { status: "processing", total: 3, queued: 1, processing: 1, done: 1, failed: 0 };
  const allDone = { status: "done", total: 3, queued: 0, processing: 0, done: 3, failed: 0 };
  const partial = { status: "done", total: 3, queued: 0, processing: 0, done: 2, failed: 1 };
  const allFailed = { status: "failed", total: 2, queued: 0, processing: 0, done: 0, failed: 2 };
  const unknown = { status: "stalled_v9", total: 1, queued: 0, processing: 0, done: 0, failed: 0 };

  assert.equal(isBatchActive(queued), true);
  assert.equal(isBatchTerminal(queued), false);
  assert.equal(getBatchStatusMeta(queued).label, "Queued");

  assert.equal(isBatchActive(processing), true);
  assert.equal(isBatchTerminal(processing), false);
  assert.equal(getBatchStatusMeta(processing).label, "Processing");

  assert.equal(isBatchActive(allDone), false);
  assert.equal(isBatchTerminal(allDone), true);
  assert.equal(isBatchPartialSuccess(allDone), false);
  assert.equal(getBatchStatusMeta(allDone).label, "Completed");

  assert.equal(isBatchActive(partial), false);
  assert.equal(isBatchTerminal(partial), true);
  assert.equal(isBatchPartialSuccess(partial), true);
  assert.equal(getBatchStatusMeta(partial).label, "Completed with failures");
  assert.equal(getBatchStatusMeta(partial).variant, "warning");

  assert.equal(isBatchActive(allFailed), false);
  assert.equal(isBatchTerminal(allFailed), true);
  assert.equal(getBatchStatusMeta(allFailed).label, "Failed");

  // Unknown future status is never silently converted to success
  assert.equal(isBatchTerminal(unknown), false);
  assert.equal(getBatchStatusMeta(unknown).variant, "neutral");
  assert.notEqual(getBatchStatusMeta(unknown).label, "Completed");
});

test("computeBatchProgress handles standard, partial, empty, and inconsistent count totals safely", () => {
  assert.deepEqual(
    computeBatchProgress({ total: 4, queued: 1, processing: 1, done: 1, failed: 1 }),
    { settled: 2, effectiveTotal: 4, percent: 50 },
  );

  // Empty / zero total batch
  assert.deepEqual(
    computeBatchProgress({ total: 0, queued: 0, processing: 0, done: 0, failed: 0 }),
    { settled: 0, effectiveTotal: 0, percent: 0 },
  );

  // Inconsistent counts where done + failed > total clamp cleanly to 100%
  const inconsistent = computeBatchProgress({ total: 2, queued: 0, processing: 0, done: 3, failed: 1 });
  assert.equal(inconsistent.percent, 100);
  assert.equal(inconsistent.effectiveTotal, 4);
});

test("isBatchItemRetryable allows only failed items for writable non-suspended roles", () => {
  const recruiterCtx = {
    activeOrganization: { id: 1, role: "recruiter" },
    activeRole: "recruiter",
    isActiveOrgSuspended: false,
  };
  const viewerCtx = {
    activeOrganization: { id: 1, role: "viewer" },
    activeRole: "viewer",
    isActiveOrgSuspended: false,
  };
  const suspendedCtx = {
    activeOrganization: { id: 1, role: "owner" },
    activeRole: "owner",
    isActiveOrgSuspended: true,
  };

  assert.equal(isBatchItemRetryable({ status: "failed" }, recruiterCtx), true);
  assert.equal(isBatchItemRetryable({ status: "done" }, recruiterCtx), false);
  assert.equal(isBatchItemRetryable({ status: "queued" }, recruiterCtx), false);
  assert.equal(isBatchItemRetryable({ status: "processing" }, recruiterCtx), false);
  assert.equal(isBatchItemRetryable({ status: "failed" }, viewerCtx), false);
  assert.equal(isBatchItemRetryable({ status: "failed" }, suspendedCtx), false);
});

test("getBatchItemStatusMeta distinguishes item statuses and handles unknown values safely", () => {
  assert.equal(getBatchItemStatusMeta("queued").label, "Queued");
  assert.equal(getBatchItemStatusMeta("processing").label, "Processing");
  assert.equal(getBatchItemStatusMeta("done").label, "Completed");
  assert.equal(getBatchItemStatusMeta("failed").label, "Failed");
  assert.equal(getBatchItemStatusMeta("custom_future").variant, "neutral");
});

test("didBatchAddCompletedWork triggers only when done count increases", () => {
  assert.equal(didBatchAddCompletedWork({ done: 1 }, { done: 2 }), true);
  assert.equal(didBatchAddCompletedWork({ done: 2 }, { done: 2 }), false);
  assert.equal(didBatchAddCompletedWork(null, { done: 1 }), false);
  assert.equal(formatShortBatchId("12345678-abcd-ef01-2345-6789abcdef01"), "12345678");
});
