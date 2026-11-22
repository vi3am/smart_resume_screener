import {
  MAX_RESUME_BATCH_BYTES,
  MAX_RESUME_FILE_BYTES,
  MAX_RESUME_UPLOAD_FILES,
} from "./uploadLimits.js";

/**
 * Client-side pre-upload validation aligned with backend resume_uploads.py.
 *
 * These checks give recruiters immediate feedback before uploading, while the
 * FastAPI backend remains authoritative for MIME, PDF magic-byte, DOCX ZIP,
 * duplicate, and rate/queue validation.
 */

export const MAX_RESUME_FILENAME_LENGTH = 255;

export const ALLOWED_RESUME_EXTENSIONS = [".pdf", ".docx"];

export const ALLOWED_RESUME_MIME_TYPES = {
  ".pdf": "application/pdf",
  ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
};

export const RESUME_FILE_ACCEPT_ATTRIBUTE =
  ".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document";

const ACTIVE_RESUME_STATUSES = new Set(["queued", "processing", "done"]);

export function sanitizeResumeFilename(rawName) {
  if (typeof rawName !== "string") return "";
  const normalized = rawName.replaceAll("\\", "/");
  const basename = normalized.slice(normalized.lastIndexOf("/") + 1);
  return basename.trim();
}

export function getFileExtension(filename) {
  const clean = sanitizeResumeFilename(filename);
  const dotIndex = clean.lastIndexOf(".");
  if (dotIndex <= 0 || dotIndex === clean.length - 1) return "";
  return clean.slice(dotIndex).toLowerCase();
}

export function formatBytes(bytes) {
  if (typeof bytes !== "number" || !Number.isFinite(bytes) || bytes <= 0) {
    return "0 B";
  }
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MiB`;
}

export function getActiveResumeFilenames(existingResumes) {
  const active = new Set();
  if (!Array.isArray(existingResumes)) return active;
  for (const resume of existingResumes) {
    if (!resume || !ACTIVE_RESUME_STATUSES.has(resume.status)) continue;
    const clean = sanitizeResumeFilename(resume.filename);
    if (clean) active.add(clean);
  }
  return active;
}

export function getFailedResumeFilenames(existingResumes) {
  const failed = new Set();
  if (!Array.isArray(existingResumes)) return failed;
  for (const resume of existingResumes) {
    if (!resume || resume.status !== "failed") continue;
    const clean = sanitizeResumeFilename(resume.filename);
    if (clean) failed.add(clean);
  }
  return failed;
}

export function validateResumeSelection(files, existingResumes = []) {
  const fileList = Array.isArray(files) ? files : [];
  const activeFilenames = getActiveResumeFilenames(existingResumes);
  const failedFilenames = getFailedResumeFilenames(existingResumes);
  const seenInSelection = new Set();

  const batchErrors = [];
  let totalBytes = 0;

  if (fileList.length > MAX_RESUME_UPLOAD_FILES) {
    batchErrors.push(
      `Too many files selected. Upload at most ${MAX_RESUME_UPLOAD_FILES} files per batch.`,
    );
  }

  const items = fileList.map((file, index) => {
    const filename = sanitizeResumeFilename(file?.name);
    const size = typeof file?.size === "number" && Number.isFinite(file.size) ? file.size : 0;
    const mimeType = typeof file?.type === "string"
      ? file.type.split(";", 1)[0].trim().toLowerCase()
      : "";
    const extension = getFileExtension(filename);

    totalBytes += size;

    const errors = [];
    const warnings = [];
    const notices = [];
    let isDuplicateInSelection = false;
    let isDuplicateActive = false;
    let isReuploadOfFailed = false;

    if (!filename) {
      errors.push("Invalid or empty filename.");
    } else if (filename.length > MAX_RESUME_FILENAME_LENGTH) {
      errors.push(`Filename must be ${MAX_RESUME_FILENAME_LENGTH} characters or fewer.`);
    } else if (!ALLOWED_RESUME_EXTENSIONS.includes(extension)) {
      errors.push(
        extension
          ? `Unsupported file type (${extension}). Only PDF and DOCX files are allowed.`
          : "Missing file extension. Only PDF and DOCX files are allowed.",
      );
    } else if (mimeType !== ALLOWED_RESUME_MIME_TYPES[extension]) {
      errors.push(
        "File MIME type does not match a supported PDF or DOCX document.",
      );
    }

    if (size > MAX_RESUME_FILE_BYTES) {
      errors.push("File exceeds the 5 MiB individual file limit.");
    }

    if (filename) {
      if (seenInSelection.has(filename)) {
        isDuplicateInSelection = true;
        warnings.push("A file with this name appears more than once in your selection.");
      } else {
        seenInSelection.add(filename);
      }

      if (activeFilenames.has(filename)) {
        isDuplicateActive = true;
        warnings.push(
          "A resume with this filename was already uploaded for this job. The server will reject active duplicates.",
        );
      } else if (failedFilenames.has(filename)) {
        isReuploadOfFailed = true;
        notices.push(
          "A previous upload with this filename failed and can be re-uploaded to re-queue it.",
        );
      }
    }

    return {
      index,
      file,
      filename: filename || "unnamed",
      size,
      extension,
      errors,
      warnings,
      notices,
      isDuplicateInSelection,
      isDuplicateActive,
      isReuploadOfFailed,
      isValid: errors.length === 0,
    };
  });

  if (totalBytes > MAX_RESUME_BATCH_BYTES) {
    batchErrors.push(
      `Total selection (${formatBytes(totalBytes)}) exceeds the 100 MiB batch limit.`,
    );
  }

  const validCount = items.filter((item) => item.isValid).length;
  const invalidCount = items.length - validCount;
  const warningCount = items.filter((item) => item.warnings.length > 0).length;

  return {
    items,
    batchErrors,
    totalFiles: items.length,
    totalBytes,
    validCount,
    invalidCount,
    warningCount,
    canSubmit: items.length > 0 && batchErrors.length === 0 && invalidCount === 0,
  };
}
