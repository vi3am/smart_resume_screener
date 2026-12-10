import assert from "node:assert/strict";
import test from "node:test";
import {
  detectResumeStatusTransitions,
  formatResumeTransitionMessages,
  hasInFlightBatches,
  hasInFlightJobWork,
  hasInFlightResumes,
  isResumeInFlight,
  resolveTrackedUpload,
  upsertResumeItem,
} from "./resumeLiveSync.js";

test("isResumeInFlight and hasInFlightJobWork identify queued and processing states", () => {
  assert.equal(isResumeInFlight({ status: "queued" }), true);
  assert.equal(isResumeInFlight({ status: "processing" }), true);
  assert.equal(isResumeInFlight({ status: "done" }), false);
  assert.equal(isResumeInFlight({ status: "failed" }), false);
  assert.equal(isResumeInFlight(null), false);

  assert.equal(hasInFlightResumes([{ id: 1, status: "done" }, { id: 2, status: "processing" }]), true);
  assert.equal(hasInFlightResumes([{ id: 1, status: "done" }]), false);
  assert.equal(hasInFlightBatches([{ batch_id: "b1", status: "queued", queued: 1 }]), true);
  assert.equal(hasInFlightBatches([{ batch_id: "b1", status: "done", queued: 0, processing: 0, done: 1 }]), false);

  assert.equal(hasInFlightJobWork({ resumes: [{ id: 1, status: "queued" }], batches: [] }), true);
  assert.equal(hasInFlightJobWork({ resumes: [], batches: [{ batch_id: "b1", status: "processing", processing: 1 }] }), true);
  assert.equal(hasInFlightJobWork({ resumes: [{ id: 1, status: "done" }], batches: [{ batch_id: "b1", status: "done", done: 1 }] }), false);
});

test("upsertResumeItem appends new resumes and updates existing ones by id", () => {
  const initial = [
    { id: 10, filename: "a.pdf", status: "done" },
    { id: 11, filename: "b.pdf", status: "queued" },
  ];

  const added = upsertResumeItem(initial, { id: 12, filename: "c.pdf", status: "queued" });
  assert.equal(added.length, 3);
  assert.equal(added[2].id, 12);

  const updated = upsertResumeItem(added, { id: 11, filename: "b.pdf", status: "done" });
  assert.equal(updated.length, 3);
  assert.equal(updated[1].status, "done");

  assert.equal(upsertResumeItem(initial, null), initial);
  assert.equal(upsertResumeItem(initial, { filename: "no-id.pdf" }), initial);
});

test("detectResumeStatusTransitions tracks transitions and newly settled resumes", () => {
  const prev = [
    { id: 1, status: "queued" },
    { id: 2, status: "processing" },
    { id: 3, status: "done" },
  ];
  const next = [
    { id: 1, status: "done" },
    { id: 2, status: "failed" },
    { id: 3, status: "done" },
    { id: 4, status: "done" },
    { id: 5, status: "queued" },
  ];

  const transitions = detectResumeStatusTransitions(prev, next);
  assert.deepEqual(transitions, {
    newlyDone: 2,
    newlyFailed: 1,
    statusChanged: 4,
  });
});

test("formatResumeTransitionMessages formats done, failed, and mixed transitions independently", () => {
  assert.deepEqual(formatResumeTransitionMessages({ newlyDone: 0, newlyFailed: 0 }), {
    doneMessage: "",
    failedMessage: "",
    announcement: "",
  });

  assert.deepEqual(formatResumeTransitionMessages({ newlyDone: 1, newlyFailed: 0 }), {
    doneMessage: "1 resume finished processing.",
    failedMessage: "",
    announcement: "1 resume finished processing.",
  });

  assert.deepEqual(formatResumeTransitionMessages({ newlyDone: 0, newlyFailed: 1 }), {
    doneMessage: "",
    failedMessage: "1 resume failed during processing.",
    announcement: "1 resume failed during processing.",
  });

  assert.deepEqual(formatResumeTransitionMessages({ newlyDone: 3, newlyFailed: 2 }), {
    doneMessage: "3 resumes finished processing.",
    failedMessage: "2 resumes failed during processing.",
    announcement: "3 resumes finished processing. 2 resumes failed during processing.",
  });
});

test("resolveTrackedUpload merges live resume and batch snapshots through lifecycle completion", () => {
  assert.equal(resolveTrackedUpload(null, [], []), null);

  const singleUpload = {
    type: "single",
    resume: { id: 42, filename: "alice.pdf", status: "queued" },
  };
  const liveProcessing = resolveTrackedUpload(
    singleUpload,
    [{ id: 42, filename: "alice.pdf", status: "processing" }],
    [],
  );
  assert.equal(liveProcessing.type, "single");
  assert.equal(liveProcessing.resume.status, "processing");
  assert.equal(liveProcessing.isActive, true);

  const liveDone = resolveTrackedUpload(
    singleUpload,
    [{ id: 42, filename: "alice.pdf", status: "done", parsed_data: { name: "Alice" } }],
    [],
  );
  assert.equal(liveDone.resume.status, "done");
  assert.equal(liveDone.isActive, false);

  const batchUpload = {
    type: "batch",
    batch: { batch_id: "batch-99", status: "queued", total: 2, queued: 2, processing: 0, done: 0, failed: 0 },
  };
  const liveBatchDone = resolveTrackedUpload(
    batchUpload,
    [],
    [{ batch_id: "batch-99", status: "done", total: 2, queued: 0, processing: 0, done: 1, failed: 1 }],
  );
  assert.equal(liveBatchDone.type, "batch");
  assert.equal(liveBatchDone.isActive, false);
  assert.deepEqual(liveBatchDone.progress, { settled: 2, effectiveTotal: 2, percent: 100 });
});

test("resolveTrackedUpload clears deleted single uploads and marks deleted batch items", () => {
  const singleUpload = {
    type: "single",
    resume: { id: 42, filename: "alice.pdf", status: "done" },
  };
  assert.equal(
    resolveTrackedUpload(singleUpload, [], [], new Set([42])),
    null,
  );
  assert.equal(
    resolveTrackedUpload(singleUpload, [], [], new Set([99]))?.resume?.id,
    42,
  );

  const batchUpload = {
    type: "batch",
    batch: {
      batch_id: "batch-100",
      status: "done",
      total: 2,
      queued: 0,
      processing: 0,
      done: 2,
      failed: 0,
      results: [
        { item_id: 1, filename: "a.pdf", status: "done", resume_id: 101 },
        { item_id: 2, filename: "b.pdf", status: "done", resume_id: 102 },
      ],
    },
  };
  const trackedBatch = resolveTrackedUpload(batchUpload, [], [], new Set([101]));
  assert.equal(trackedBatch.batch.results[0].deleted, true);
  assert.equal(trackedBatch.batch.results[1].deleted, undefined);

  assert.equal(
    resolveTrackedUpload(batchUpload, [], [], new Set([101, 102])),
    null,
  );
  assert.equal(
    resolveTrackedUpload(batchUpload, [], [], null, new Set(["batch-100"])),
    null,
  );
});
