import assert from "node:assert/strict";
import test from "node:test";
import {
  BASE_POLL_INTERVAL_MS,
  MAX_CONSECUTIVE_POLL_ERRORS,
  MAX_POLL_BACKOFF_MS,
  computeNextPollDelay,
  createBatchPoller,
} from "./batchPolling.js";

function createFakeTimerHarness() {
  let nextId = 1;
  const timers = new Map();
  return {
    timers,
    scheduleTimer(fn, delayMs) {
      const id = nextId++;
      timers.set(id, { fn, delayMs });
      return id;
    },
    cancelTimer(id) {
      timers.delete(id);
    },
    pendingCount() {
      return timers.size;
    },
    latestDelay() {
      const entries = Array.from(timers.values());
      return entries.length > 0 ? entries[entries.length - 1].delayMs : null;
    },
    async flushNext() {
      const first = timers.entries().next();
      if (first.done) return false;
      const [id, entry] = first.value;
      timers.delete(id);
      await entry.fn();
      return true;
    },
  };
}

test("computeNextPollDelay applies bounded exponential backoff", () => {
  assert.equal(computeNextPollDelay(0), BASE_POLL_INTERVAL_MS);
  assert.equal(computeNextPollDelay(1), BASE_POLL_INTERVAL_MS * 2);
  assert.equal(computeNextPollDelay(2), BASE_POLL_INTERVAL_MS * 4);
  assert.equal(computeNextPollDelay(10), MAX_POLL_BACKOFF_MS);
});

test("poller polls active batch and stops automatically when batch reaches terminal state", async () => {
  const harness = createFakeTimerHarness();
  const responses = [
    { batch_id: "b1", status: "processing", queued: 0, processing: 1, done: 0, failed: 0 },
    { batch_id: "b1", status: "done", queued: 0, processing: 0, done: 1, failed: 0 },
  ];
  let fetchCount = 0;
  const received = [];

  const poller = createBatchPoller({
    fetchBatch: async () => responses[fetchCount++],
    isActive: (b) => b.status === "queued" || b.status === "processing",
    isDocumentHidden: () => false,
    onData: (b) => received.push(b.status),
    scheduleTimer: harness.scheduleTimer,
    cancelTimer: harness.cancelTimer,
  });

  poller.start({ batch_id: "b1", status: "queued", queued: 1, processing: 0, done: 0, failed: 0 });
  assert.equal(harness.pendingCount(), 1);
  assert.equal(harness.latestDelay(), BASE_POLL_INTERVAL_MS);

  // Tick 1: still processing -> schedules another poll
  await harness.flushNext();
  assert.deepEqual(received, ["processing"]);
  assert.equal(harness.pendingCount(), 1);

  // Tick 2: terminal done -> stops scheduling
  await harness.flushNext();
  assert.deepEqual(received, ["processing", "done"]);
  assert.equal(harness.pendingCount(), 0);
  assert.equal(poller.isRunning(), false);
});

test("poller never starts for an already-terminal batch and cancels cleanly on stop()", () => {
  const harness = createFakeTimerHarness();
  let called = 0;

  const poller = createBatchPoller({
    fetchBatch: async () => {
      called += 1;
      return { status: "done" };
    },
    isActive: (b) => b.status === "queued" || b.status === "processing",
    isDocumentHidden: () => false,
    scheduleTimer: harness.scheduleTimer,
    cancelTimer: harness.cancelTimer,
  });

  poller.start({ status: "done" });
  assert.equal(harness.pendingCount(), 0);
  assert.equal(called, 0);

  poller.start({ status: "queued" });
  assert.equal(harness.pendingCount(), 1);
  poller.stop();
  assert.equal(harness.pendingCount(), 0);
  assert.equal(poller.isRunning(), false);
});

test("poller prevents overlapping requests during concurrent manual refresh", async () => {
  const harness = createFakeTimerHarness();
  let resolveFetch;
  let fetchCount = 0;

  const poller = createBatchPoller({
    fetchBatch: () => {
      fetchCount += 1;
      return new Promise((resolve) => {
        resolveFetch = resolve;
      });
    },
    isActive: (b) => b.status === "processing",
    isDocumentHidden: () => false,
    scheduleTimer: harness.scheduleTimer,
    cancelTimer: harness.cancelTimer,
  });

  const p1 = poller.refreshNow();
  const p2 = poller.refreshNow();
  assert.equal(fetchCount, 1);

  resolveFetch({ status: "done" });
  await Promise.all([p1, p2]);
  assert.equal(fetchCount, 1);
});

test("poller pauses while document is hidden and resumes when visible again", async () => {
  const harness = createFakeTimerHarness();
  let hidden = true;
  let fetchCount = 0;

  const poller = createBatchPoller({
    fetchBatch: async () => {
      fetchCount += 1;
      return { status: "processing" };
    },
    isActive: (b) => b.status === "queued" || b.status === "processing",
    isDocumentHidden: () => hidden,
    scheduleTimer: harness.scheduleTimer,
    cancelTimer: harness.cancelTimer,
  });

  poller.start({ status: "queued" });
  // Hidden at start -> no timer scheduled
  assert.equal(harness.pendingCount(), 0);
  assert.equal(fetchCount, 0);

  // Document becomes visible -> triggers one check and schedules next poll
  hidden = false;
  await poller.handleVisibilityChange();
  assert.equal(fetchCount, 1);
  assert.equal(harness.pendingCount(), 1);

  // Document hides again -> cancels pending timer
  hidden = true;
  await poller.handleVisibilityChange();
  assert.equal(harness.pendingCount(), 0);
});

test("poller applies bounded backoff on errors and stops after maxConsecutiveErrors until manual refresh", async () => {
  const harness = createFakeTimerHarness();
  let shouldFail = true;
  const errors = [];

  const poller = createBatchPoller({
    fetchBatch: async () => {
      if (shouldFail) throw new Error("Network timeout");
      return { status: "done" };
    },
    isActive: (b) => b.status === "queued" || b.status === "processing",
    isDocumentHidden: () => false,
    onError: (err, info) => errors.push(info),
    scheduleTimer: harness.scheduleTimer,
    cancelTimer: harness.cancelTimer,
  });

  poller.start({ status: "queued" });

  for (let i = 1; i <= MAX_CONSECUTIVE_POLL_ERRORS; i++) {
    await harness.flushNext();
  }

  assert.equal(errors.length, MAX_CONSECUTIVE_POLL_ERRORS);
  assert.equal(errors[errors.length - 1].pausedOnError, true);
  assert.equal(harness.pendingCount(), 0);

  // Manual refresh recovers cleanly
  shouldFail = false;
  await poller.refreshNow();
  assert.equal(poller.isRunning(), false);
});

test("poller supports one-shot manual refresh without starting recurring loop when resumeLoop is false", async () => {
  const harness = createFakeTimerHarness();
  let fetchCount = 0;

  const poller = createBatchPoller({
    fetchBatch: async () => {
      fetchCount += 1;
      return { batch_id: "b1", status: "processing", queued: 0, processing: 1, done: 0, failed: 0 };
    },
    isActive: (b) => b.status === "queued" || b.status === "processing",
    isDocumentHidden: () => false,
    scheduleTimer: harness.scheduleTimer,
    cancelTimer: harness.cancelTimer,
  });

  await poller.refreshNow({ resumeLoop: false });
  assert.equal(fetchCount, 1);
  assert.equal(poller.isRunning(), false);
  assert.equal(harness.pendingCount(), 0);
});
