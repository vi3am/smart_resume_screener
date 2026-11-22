import { useMemo, useRef, useState } from "react";
import {
  FiAlertCircle,
  FiAlertTriangle,
  FiCheckCircle,
  FiFileText,
  FiInfo,
  FiTrash2,
  FiUploadCloud,
  FiX,
} from "react-icons/fi";
import { extractApiError } from "../../api/errorMessage.js";
import { uploadResume, uploadResumeBatch } from "../../api/resumesApi.js";
import {
  getResumeStatusMeta,
  shouldMarkScoringStaleAfterBatchUpload,
} from "../../utils/resumeDomain.js";
import {
  RESUME_FILE_ACCEPT_ATTRIBUTE,
  formatBytes,
  validateResumeSelection,
} from "../../utils/resumeUploadValidation.js";
import { markScoringStale } from "../../utils/scoringState.js";
import { MAX_RESUME_UPLOAD_FILES } from "../../utils/uploadLimits.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Badge from "../ui/Badge.jsx";
import Button from "../ui/Button.jsx";

function formatUploadErrorTitle(status) {
  if (status === 503) return "Processing queue unavailable";
  if (status === 429) return "Upload limit reached";
  if (status === 413) return "Upload exceeds size limit";
  if (status === 403) return "Upload not permitted";
  return "Upload rejected";
}

export default function ResumeUploadDropzone({
  jobId,
  existingResumes = [],
  disabled = false,
  onUploaded,
  onInspectBatch,
}) {
  const [selectedFiles, setSelectedFiles] = useState([]);
  const [isDragOver, setIsDragOver] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadPercent, setUploadPercent] = useState(null);
  const [uploadError, setUploadError] = useState({ title: "", message: "" });
  const [uploadResult, setUploadResult] = useState(null);

  const fileInputRef = useRef(null);
  const uploadingRef = useRef(false);

  const validation = useMemo(
    () => validateResumeSelection(selectedFiles, existingResumes),
    [selectedFiles, existingResumes],
  );

  function addFiles(incomingFileList) {
    if (disabled || uploading) return;
    const incoming = Array.from(incomingFileList || []).filter(Boolean);
    if (incoming.length === 0) return;

    setSelectedFiles((prev) => [...prev, ...incoming]);
    setUploadError({ title: "", message: "" });
  }

  function handleFileInputChange(event) {
    addFiles(event.target.files);
    if (event.target) {
      event.target.value = "";
    }
  }

  function handleDrop(event) {
    event.preventDefault();
    setIsDragOver(false);
    if (disabled || uploading) return;
    addFiles(event.dataTransfer?.files);
  }

  function handleDragOver(event) {
    event.preventDefault();
    if (!disabled && !uploading && !isDragOver) {
      setIsDragOver(true);
    }
  }

  function handleDragLeave(event) {
    event.preventDefault();
    if (event.currentTarget.contains(event.relatedTarget)) return;
    setIsDragOver(false);
  }

  function handleRemoveFile(indexToRemove) {
    if (uploading) return;
    setSelectedFiles((prev) => prev.filter((_, idx) => idx !== indexToRemove));
    setUploadError({ title: "", message: "" });
  }

  function handleRemoveInvalidFiles() {
    if (uploading) return;
    const validIndexes = new Set(
      validation.items.filter((item) => item.isValid).map((item) => item.index),
    );
    setSelectedFiles((prev) => prev.filter((_, idx) => validIndexes.has(idx)));
  }

  function handleClearSelection() {
    if (uploading) return;
    setSelectedFiles([]);
    setUploadError({ title: "", message: "" });
  }

  async function handleSubmitUpload() {
    if (disabled || uploadingRef.current || !validation.canSubmit) return;

    uploadingRef.current = true;
    setUploading(true);
    setUploadPercent(0);
    setUploadError({ title: "", message: "" });
    setUploadResult(null);

    const onUploadProgress = (progressEvent) => {
      if (progressEvent?.total && progressEvent.total > 0) {
        const pct = Math.min(
          100,
          Math.round((progressEvent.loaded / progressEvent.total) * 100),
        );
        setUploadPercent(pct);
      }
    };

    const uploadedFiles = [...selectedFiles];

    try {
      let batchId = null;
      let batchResponse = null;
      if (uploadedFiles.length === 1) {
        const response = await uploadResume(jobId, uploadedFiles[0], { onUploadProgress });
        if (response?.id && response.status !== "failed") {
          markScoringStale(jobId);
        }
        batchId = response?.batch_id ?? null;
        setUploadResult({ type: "single", resume: response });
      } else {
        const response = await uploadResumeBatch(jobId, uploadedFiles, { onUploadProgress });
        if (shouldMarkScoringStaleAfterBatchUpload(response)) {
          markScoringStale(jobId);
        }
        batchId = response?.batch_id ?? null;
        batchResponse = response ?? null;
        setUploadResult({ type: "batch", batch: response });
      }

      setSelectedFiles([]);
      onUploaded?.({ files: uploadedFiles, batchId, batch: batchResponse });
    } catch (error) {
      const parsed = extractApiError(
        error,
        "Unable to upload resumes right now. Please try again.",
      );
      setUploadError({
        title: formatUploadErrorTitle(parsed.status),
        message: parsed.message,
      });
    } finally {
      uploadingRef.current = false;
      setUploading(false);
      setUploadPercent(null);
    }
  }

  return (
    <div className="surface-card p-5 sm:p-6 space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-ink">Upload resumes</h3>
          <p className="text-xs text-ink-muted mt-0.5">
            Accepted formats: PDF and DOCX · Max 5 MiB per file · Up to {MAX_RESUME_UPLOAD_FILES} files (100 MiB total) per batch.
          </p>
        </div>
      </div>

      <div
        onDrop={handleDrop}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        className={[
          "rounded-xl border border-dashed p-4 sm:p-5 transition-colors flex flex-col sm:flex-row sm:items-center justify-between gap-4",
          isDragOver
            ? "border-brand bg-brand-soft/65"
            : "border-line-strong bg-surface-subtle/45 hover:bg-surface-subtle/75",
          disabled ? "opacity-60" : "",
        ].join(" ")}
      >
        <input
          ref={fileInputRef}
          id={`resume-upload-input-${jobId}`}
          type="file"
          multiple
          accept={RESUME_FILE_ACCEPT_ATTRIBUTE}
          disabled={disabled || uploading}
          onChange={handleFileInputChange}
          className="sr-only"
          aria-label="Choose PDF or DOCX resume files to upload"
        />

        <div className="flex items-start sm:items-center gap-3.5 min-w-0">
          <span
            className="h-10 w-10 rounded-xl bg-surface border border-line text-brand shadow-2xs flex items-center justify-center shrink-0"
            aria-hidden="true"
          >
            <FiUploadCloud className="h-5 w-5" />
          </span>

          <div className="min-w-0">
            <p className="text-sm font-semibold text-ink">
              Drag and drop PDF or DOCX resumes here
            </p>
            <p className="text-xs text-ink-muted mt-0.5 leading-relaxed">
              Select one file for an individual upload or multiple files for a batch upload.
            </p>
          </div>
        </div>

        <div className="shrink-0">
          <Button
            type="button"
            variant="secondary"
            disabled={disabled || uploading}
            onClick={() => fileInputRef.current?.click()}
          >
            <FiFileText className="h-4 w-4" aria-hidden="true" />
            Choose files
          </Button>
        </div>
      </div>

      {validation.batchErrors.length > 0 && (
        <GlobalNoticeBanner
          variant="error"
          title="Selection exceeds upload limits"
          message={validation.batchErrors.join(" ")}
        />
      )}

      {selectedFiles.length > 0 && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-semibold text-ink tabular-nums">
              {validation.totalFiles} {validation.totalFiles === 1 ? "file" : "files"} selected ({formatBytes(validation.totalBytes)})
              {validation.invalidCount > 0 && (
                <span className="text-danger-text font-medium">
                  {" "}· {validation.invalidCount} invalid
                </span>
              )}
              {validation.warningCount > 0 && (
                <span className="text-warning-text font-medium">
                  {" "}· {validation.warningCount} {validation.warningCount === 1 ? "warning" : "warnings"}
                </span>
              )}
            </span>

            <div className="flex flex-wrap items-center gap-2">
              {validation.invalidCount > 0 && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  disabled={uploading}
                  onClick={handleRemoveInvalidFiles}
                >
                  Remove invalid
                </Button>
              )}
              <Button
                type="button"
                variant="ghost"
                size="sm"
                disabled={uploading}
                onClick={handleClearSelection}
              >
                <FiTrash2 className="h-3.5 w-3.5" aria-hidden="true" />
                Clear all
              </Button>
            </div>
          </div>

          <ul
            className="divide-y divide-line rounded-lg border border-line bg-surface max-h-72 overflow-y-auto"
            aria-label="Selected files ready for upload"
          >
            {validation.items.map((item) => (
              <li
                key={`${item.filename}-${item.index}`}
                className="px-3.5 py-2.5 flex items-start justify-between gap-3"
              >
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-medium text-ink break-words">
                      {item.filename}
                    </span>
                    <span className="text-xs text-ink-muted tabular-nums whitespace-nowrap">
                      {formatBytes(item.size)}
                    </span>
                    {!item.isValid ? (
                      <Badge variant="danger">Invalid</Badge>
                    ) : item.warnings.length > 0 ? (
                      <Badge variant="warning">Warning</Badge>
                    ) : (
                      <Badge variant="success">Ready</Badge>
                    )}
                  </div>

                  {item.errors.map((err) => (
                    <p
                      key={err}
                      role="alert"
                      className="text-xs text-danger-text flex items-start gap-1.5 leading-snug"
                    >
                      <FiAlertCircle className="h-3.5 w-3.5 mt-0.5 shrink-0" aria-hidden="true" />
                      <span>{err}</span>
                    </p>
                  ))}

                  {item.warnings.map((warn) => (
                    <p
                      key={warn}
                      className="text-xs text-warning-text flex items-start gap-1.5 leading-snug"
                    >
                      <FiAlertTriangle className="h-3.5 w-3.5 mt-0.5 shrink-0" aria-hidden="true" />
                      <span>{warn}</span>
                    </p>
                  ))}

                  {item.notices.map((note) => (
                    <p
                      key={note}
                      className="text-xs text-info-text flex items-start gap-1.5 leading-snug"
                    >
                      <FiInfo className="h-3.5 w-3.5 mt-0.5 shrink-0" aria-hidden="true" />
                      <span>{note}</span>
                    </p>
                  ))}
                </div>

                <button
                  type="button"
                  disabled={uploading}
                  onClick={() => handleRemoveFile(item.index)}
                  aria-label={`Remove ${item.filename}`}
                  className="min-h-9 min-w-9 -mr-1 inline-flex items-center justify-center rounded-md text-ink-muted hover:text-ink hover:bg-surface-subtle transition-colors shrink-0 disabled:opacity-50"
                >
                  <FiX className="h-4 w-4" aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>

          {uploading && (
            <div className="space-y-1.5" role="status" aria-live="polite">
              <div className="flex items-center justify-between text-xs text-ink-secondary">
                <span>
                  Uploading {selectedFiles.length === 1 ? "resume" : `${selectedFiles.length} resumes`}...
                </span>
                {uploadPercent !== null && (
                  <span className="tabular-nums font-semibold">{uploadPercent}%</span>
                )}
              </div>
              <div
                role="progressbar"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={uploadPercent ?? 0}
                aria-label="Upload transfer progress"
                className="h-2 w-full rounded-full bg-surface-subtle overflow-hidden"
              >
                <div
                  className="h-full bg-brand-accent transition-[width] duration-150"
                  style={{ width: `${uploadPercent ?? 15}%` }}
                />
              </div>
            </div>
          )}

          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1">
            <p className="text-xs text-ink-muted">
              {selectedFiles.length === 1
                ? "Single upload mode: validates strictly and queues the file."
                : "Batch upload mode: valid files are queued even if another file fails server validation."}
            </p>
            <Button
              type="button"
              variant="primary"
              disabled={disabled || !validation.canSubmit}
              loading={uploading}
              loadingLabel="Uploading..."
              onClick={handleSubmitUpload}
              className="shrink-0"
            >
              <FiUploadCloud className="h-4 w-4" aria-hidden="true" />
              {selectedFiles.length === 1
                ? "Upload 1 resume"
                : `Upload ${selectedFiles.length} resumes`}
            </Button>
          </div>
        </div>
      )}

      {uploadError.message && (
        <GlobalNoticeBanner
          variant="error"
          title={uploadError.title}
          message={uploadError.message}
          onDismiss={() => setUploadError({ title: "", message: "" })}
        />
      )}

      <div aria-live="polite" className="space-y-3">
        {uploadResult?.type === "single" && uploadResult.resume && (
          <GlobalNoticeBanner
            variant={uploadResult.resume.status === "failed" ? "warning" : "info"}
            title={
              uploadResult.resume.status === "failed"
                ? "Resume recorded with a failure"
                : "Resume accepted and queued"
            }
            message={
              uploadResult.resume.status === "failed"
                ? `"${uploadResult.resume.filename}" could not be queued: ${uploadResult.resume.failure_reason || "Unknown error."}`
                : `"${uploadResult.resume.filename}" was accepted (status: ${getResumeStatusMeta(uploadResult.resume.status).label}). Extraction runs asynchronously in the background — use Refresh in the resume list to check progress.`
            }
            onDismiss={() => setUploadResult(null)}
          />
        )}

        {uploadResult?.type === "batch" && uploadResult.batch && (
          <div className="rounded-lg border border-line bg-surface-subtle/60 p-4 space-y-3">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <FiCheckCircle className="h-4 w-4 text-brand shrink-0" aria-hidden="true" />
                  <h4 className="text-sm font-semibold text-ink">
                    Batch upload received
                  </h4>
                  <Badge variant={getResumeStatusMeta(uploadResult.batch.status).variant}>
                    {getResumeStatusMeta(uploadResult.batch.status).label}
                  </Badge>
                </div>
                <p className="mt-1 text-xs text-ink-secondary leading-relaxed">
                  {uploadResult.batch.queued > 0 || uploadResult.batch.processing > 0
                    ? `${uploadResult.batch.queued + uploadResult.batch.processing} of ${uploadResult.batch.total} file(s) accepted for asynchronous background processing. Use Refresh below to check updated statuses.`
                    : `Processed initial submission for ${uploadResult.batch.total} file(s).`}
                  {uploadResult.batch.failed > 0 && (
                    <span className="font-medium text-danger-text">
                      {" "}{uploadResult.batch.failed} file(s) failed initial validation or enqueueing.
                    </span>
                  )}
                </p>
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                {onInspectBatch && uploadResult.batch.batch_id && (
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() => onInspectBatch(uploadResult.batch.batch_id)}
                  >
                    Monitor batch
                  </Button>
                )}
                <button
                  type="button"
                  onClick={() => setUploadResult(null)}
                  aria-label="Dismiss batch upload summary"
                  className="min-h-9 min-w-9 -mr-1 -mt-1 inline-flex items-center justify-center rounded-md text-ink-muted hover:text-ink hover:bg-surface transition-colors shrink-0"
                >
                  <FiX className="h-4 w-4" aria-hidden="true" />
                </button>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2 text-xs tabular-nums">
              <span className="font-medium text-ink-secondary">
                {uploadResult.batch.total} {uploadResult.batch.total === 1 ? "file" : "files"}
              </span>
              <Badge variant="info">Queued: {uploadResult.batch.queued}</Badge>
              {uploadResult.batch.processing > 0 && (
                <Badge variant="warning">Processing: {uploadResult.batch.processing}</Badge>
              )}
              {uploadResult.batch.done > 0 && (
                <Badge variant="success">Completed: {uploadResult.batch.done}</Badge>
              )}
              {uploadResult.batch.failed > 0 && (
                <Badge variant="danger">Failed: {uploadResult.batch.failed}</Badge>
              )}
            </div>

            {Array.isArray(uploadResult.batch.results) && uploadResult.batch.results.length > 0 && (
              <ul
                className="divide-y divide-line rounded-md border border-line bg-surface max-h-56 overflow-y-auto"
                aria-label="Initial batch upload results"
              >
                {uploadResult.batch.results.map((item) => {
                  const meta = getResumeStatusMeta(item.status);
                  return (
                    <li
                      key={item.item_id}
                      className="px-3 py-2 flex flex-col sm:flex-row sm:items-center justify-between gap-1.5 text-xs"
                    >
                      <div className="min-w-0 flex-1">
                        <p className="font-medium text-ink break-words">{item.filename}</p>
                        {item.failure_reason && (
                          <p className="text-danger-text mt-0.5 leading-snug">
                            {item.failure_reason}
                          </p>
                        )}
                      </div>
                      <Badge variant={meta.variant} className="self-start sm:self-center shrink-0">
                        {meta.label}
                      </Badge>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
