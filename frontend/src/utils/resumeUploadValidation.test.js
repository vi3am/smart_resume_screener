import assert from "node:assert/strict";
import test from "node:test";
import {
  ALLOWED_RESUME_MIME_TYPES,
  MAX_RESUME_FILENAME_LENGTH,
  formatBytes,
  getActiveResumeFilenames,
  validateResumeSelection,
} from "./resumeUploadValidation.js";
import {
  MAX_RESUME_BATCH_BYTES,
  MAX_RESUME_FILE_BYTES,
  MAX_RESUME_UPLOAD_FILES,
} from "./uploadLimits.js";

function makeFile({
  name = "candidate.pdf",
  type = ALLOWED_RESUME_MIME_TYPES[".pdf"],
  size = 1024,
} = {}) {
  return { name, type, size };
}

test("accepts valid PDF and DOCX files with matching extensions and MIME types", () => {
  const pdf = makeFile({ name: "alice.pdf", type: "application/pdf", size: 2048 });
  const docx = makeFile({
    name: "bob.docx",
    type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    size: 4096,
  });

  const result = validateResumeSelection([pdf, docx], []);
  assert.equal(result.canSubmit, true);
  assert.equal(result.validCount, 2);
  assert.equal(result.invalidCount, 0);
  assert.deepEqual(result.batchErrors, []);
  assert.equal(result.items[0].isValid, true);
  assert.equal(result.items[1].isValid, true);
});

test("rejects unsupported file extensions and mismatched or invalid MIME types", () => {
  const txt = makeFile({ name: "notes.txt", type: "text/plain", size: 512 });
  const badPdfMime = makeFile({ name: "spoof.pdf", type: "text/plain", size: 512 });
  const swappedMime = makeFile({
    name: "wrong.docx",
    type: "application/pdf",
    size: 512,
  });
  const missingMime = makeFile({ name: "empty-mime.pdf", type: "", size: 512 });

  const result = validateResumeSelection([txt, badPdfMime, swappedMime, missingMime], []);
  assert.equal(result.canSubmit, false);
  assert.equal(result.invalidCount, 4);
  for (const item of result.items) {
    assert.equal(item.isValid, false);
    assert.ok(item.errors.length > 0);
  }
});

test("rejects files exceeding 5 MiB per-file limit", () => {
  const exactLimit = makeFile({ name: "ok.pdf", size: MAX_RESUME_FILE_BYTES });
  const tooLarge = makeFile({ name: "huge.pdf", size: MAX_RESUME_FILE_BYTES + 1 });

  const result = validateResumeSelection([exactLimit, tooLarge], []);
  assert.equal(result.items[0].isValid, true);
  assert.equal(result.items[1].isValid, false);
  assert.match(result.items[1].errors[0], /5 MiB/i);
  assert.equal(result.canSubmit, false);
});

test("rejects batches exceeding 100 files", () => {
  const files = Array.from({ length: MAX_RESUME_UPLOAD_FILES + 1 }, (_, i) =>
    makeFile({ name: `resume_${i}.pdf`, size: 1024 }),
  );

  const result = validateResumeSelection(files, []);
  assert.equal(result.canSubmit, false);
  assert.ok(result.batchErrors.some((msg) => /100/.test(msg)));
});

test("rejects batches exceeding 100 MiB total payload", () => {
  // 21 files * 5 MiB = 105 MiB (> 100 MiB batch limit, while each file <= 5 MiB)
  const files = Array.from({ length: 21 }, (_, i) =>
    makeFile({ name: `big_${i}.pdf`, size: MAX_RESUME_FILE_BYTES }),
  );
  assert.ok(files.reduce((sum, f) => sum + f.size, 0) > MAX_RESUME_BATCH_BYTES);

  const result = validateResumeSelection(files, []);
  assert.equal(result.canSubmit, false);
  assert.ok(result.batchErrors.some((msg) => /100 MiB/i.test(msg)));
});

test("rejects empty or overly long filenames", () => {
  const blank = makeFile({ name: "   ", size: 512 });
  const tooLong = makeFile({ name: `${"a".repeat(MAX_RESUME_FILENAME_LENGTH)}.pdf`, size: 512 });

  const result = validateResumeSelection([blank, tooLong], []);
  assert.equal(result.items[0].isValid, false);
  assert.equal(result.items[1].isValid, false);
  assert.equal(result.canSubmit, false);
});

test("warns on duplicate filenames within the current selection", () => {
  const first = makeFile({ name: "same.pdf", size: 1024 });
  const second = makeFile({ name: "same.pdf", size: 2048 });

  const result = validateResumeSelection([first, second], []);
  assert.equal(result.items[0].isDuplicateInSelection, false);
  assert.equal(result.items[1].isDuplicateInSelection, true);
  assert.ok(result.items[1].warnings.some((w) => /more than once/i.test(w)));
  assert.equal(result.warningCount, 1);
});

test("warns on existing active filenames while allowing re-upload of previously failed filenames", () => {
  const existingResumes = [
    { id: 1, filename: "queued.pdf", status: "queued" },
    { id: 2, filename: "processing.pdf", status: "processing" },
    { id: 3, filename: "done.pdf", status: "done" },
    { id: 4, filename: "failed.pdf", status: "failed" },
  ];

  const activeSet = getActiveResumeFilenames(existingResumes);
  assert.deepEqual([...activeSet].sort(), ["done.pdf", "processing.pdf", "queued.pdf"]);

  const selection = [
    makeFile({ name: "done.pdf" }),
    makeFile({ name: "failed.pdf" }),
  ];
  const result = validateResumeSelection(selection, existingResumes);

  assert.equal(result.items[0].isDuplicateActive, true);
  assert.ok(result.items[0].warnings.some((w) => /already uploaded/i.test(w)));
  assert.equal(result.items[1].isDuplicateActive, false);
  assert.equal(result.items[1].isReuploadOfFailed, true);
  assert.equal(result.items[1].isValid, true);
  assert.equal(result.items[1].warnings.length, 0);
  assert.ok(result.items[1].notices.some((n) => /failed/i.test(n)));
});

test("formatBytes renders human-readable sizes", () => {
  assert.equal(formatBytes(0), "0 B");
  assert.equal(formatBytes(512), "512 B");
  assert.equal(formatBytes(1536), "1.5 KB");
  assert.equal(formatBytes(5 * 1024 * 1024), "5.0 MiB");
});
