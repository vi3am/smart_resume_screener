import { useMemo, useRef, useState } from "react";
import {
  FiAlertCircle,
  FiAlertTriangle,
  FiCheckCircle,
  FiEye,
  FiFileText,
  FiInfo,
  FiLoader,
  FiTrash2,
  FiUploadCloud,
  FiX,
} from "react-icons/fi";
import { extractApiError } from "../../api/errorMessage.js";
import { uploadResume, uploadResumeBatch } from "../../api/resumesApi.js";
import { getBatchStatusMeta, isBatchPartialSuccess } from "../../utils/batchDomain.js";
import {
  getResumeStatusMeta,
  parseResumeDataSafe,
  shouldMarkScoringStaleAfterBatchUpload,
} from "../../utils/resumeDomain.js";
import { resolveTrackedUpload } from "../../utils/resumeLiveSync.js";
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
  batches = [],
  deletedResumeIds = null,
  deletedBatchIds = null,
  clearUploadToken = 0,
  liveSyncActive = false,
  disabled = false,
  onUploaded,
  onInspectBatch,
  onInspectResume,
}) {
  const [selectedFiles, setSelectedFiles] = useState([]);
  const [isDragOver, setIsDragOver] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadPercent, setUploadPercent] = useState(null);
  const [uploadError, setUploadError] = useState({ title: "", message: "" });
  const [uploadResultState, setUploadResultState] = useState({
    token: clearUploadToken,
    value: null,
  });
  const uploadResult =
    uploadResultState.token === clearUploadToken ? uploadResultState.value : null;
  const setUploadResult = (value) =>
    setUploadResultState({ token: clearUploadToken, value });

  const fileInputRef = useRef(null);
  const uploadingRef = useRef(false);

  const validation = useMemo(
    () => validateResumeSelection(selectedFiles, existingResumes),
    [selectedFiles, existingResumes],
  );

  const trackedUpload = useMemo(
    () =>
      resolveTrackedUpload(
        uploadResult,
        existingResumes,
        batches,
        deletedResumeIds,
        deletedBatchIds,
      ),
    [uploadResult, existingResumes, batches, deletedResumeIds, deletedBatchIds],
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
      let singleResumeResponse = null;
      if (uploadedFiles.length === 1) {
        const response = await uploadResume(jobId, uploadedFiles[0], { onUploadProgress });
        if (response?.id && response.status !== "failed") {
          markScoringStale(jobId);
        }
        batchId = response?.batch_id ?? null;
        singleResumeResponse = response ?? null;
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
      onUploaded?.({
        files: uploadedFiles,
        batchId,
        batch: batchResponse,
        resume: singleResumeResponse,
      });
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
            PDF or DOCX · Max 5 MiB per file · Up to {MAX_RESUME_UPLOAD_FILES} files (100 MiB total)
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
              Drop PDF or DOCX resumes here
            </p>
            <p className="text-xs text-ink-muted mt-0.5">
              Single file or batch upload.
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
                    ) : uploading ? (
                      <Badge variant="info" icon={FiLoader} iconClassName="animate-spin">
                        Uploading
                      </Badge>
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
                <span className="inline-flex items-center gap-1.5">
                  <FiLoader className="h-3.5 w-3.5 animate-spin text-brand" aria-hidden="true" />
                  {uploadPercent === 100
                    ? "Validating & queuing..."
                    : `Uploading ${selectedFiles.length === 1 ? "resume" : `${selectedFiles.length} resumes`}...`}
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
                {uploadPercent === 100 ? (
                  <div className="h-full bg-brand-accent srs-progress-indeterminate" />
                ) : (
                  <div
                    className="h-full bg-brand-accent transition-[width] duration-150"
                    style={{ width: `${uploadPercent ?? 15}%` }}
                  />
                )}
              </div>
            </div>
          )}

          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1">
            <p className="text-xs text-ink-muted">
              {selectedFiles.length === 1
                ? "Validates and queues resume."
                : "Queues valid files automatically."}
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
        {trackedUpload?.type === "single" && trackedUpload.resume && (() => {
          const trackedResume = trackedUpload.resume;
          const statusMeta = getResumeStatusMeta(trackedResume.status);
          const parsed = parseResumeDataSafe(trackedResume.parsed_data);
          const isFailed = trackedResume.status === "failed";
          const isDone = trackedResume.status === "done";
          const isProcessing = trackedResume.status === "processing";

          return (
            <div
              className={[
                "rounded-lg border p-4 space-y-2.5",
                isFailed
                  ? "border-danger-border bg-danger-bg/60"
                  : isDone
                    ? "border-success-border bg-success-bg/60"
                    : "border-line bg-surface-subtle/60",
              ].join(" ")}
            >
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    {trackedUpload.isActive ? (
                      <FiLoader className="h-4 w-4 text-brand animate-spin shrink-0" aria-hidden="true" />
                    ) : isDone ? (
                      <FiCheckCircle className="h-4 w-4 text-success-text shrink-0" aria-hidden="true" />
                    ) : (
                      <FiAlertCircle className="h-4 w-4 text-danger-text shrink-0" aria-hidden="true" />
                    )}
                    <h4 className="text-sm font-semibold text-ink">
                      {isFailed
                        ? "Upload failed"
                        : isDone
                          ? "Resume ready"
                          : isProcessing
                            ? "Extracting resume"
                            : "Resume queued"}
                    </h4>
                    <Badge
                      variant={statusMeta.variant}
                      icon={trackedUpload.isActive ? FiLoader : undefined}
                      iconClassName={trackedUpload.isActive ? "animate-spin" : ""}
                    >
                      {statusMeta.label}
                    </Badge>
                    {trackedUpload.isActive && liveSyncActive && (
                      <span className="inline-flex items-center gap-1 text-[11px] font-medium text-brand">
                        <span className="h-1.5 w-1.5 rounded-full bg-brand animate-pulse" aria-hidden="true" />
                        Live
                      </span>
                    )}
                  </div>
                  <p className="mt-1 text-xs text-ink-secondary break-words">
                    {isFailed
                      ? `"${trackedResume.filename}": ${trackedResume.failure_reason || "Unknown error."}`
                      : isDone
                        ? [
                            `"${trackedResume.filename}"`,
                            parsed.name ? `Candidate: ${parsed.name}` : null,
                            `${parsed.skills.length} ${parsed.skills.length === 1 ? "skill" : "skills"}`,
                          ]
                            .filter(Boolean)
                            .join(" · ")
                        : `"${trackedResume.filename}" · Updating automatically`}
                  </p>
                </div>

                <div className="flex items-center gap-1.5 shrink-0">
                  {isDone && trackedResume.id != null && onInspectResume && (
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      onClick={() => onInspectResume(trackedResume.id)}
                    >
                      <FiEye className="h-3.5 w-3.5" aria-hidden="true" />
                      View details
                    </Button>
                  )}
                  <button
                    type="button"
                    onClick={() => setUploadResult(null)}
                    aria-label="Dismiss upload summary"
                    className="min-h-9 min-w-9 -mr-1 -mt-1 inline-flex items-center justify-center rounded-md text-ink-muted hover:text-ink hover:bg-surface transition-colors shrink-0"
                  >
                    <FiX className="h-4 w-4" aria-hidden="true" />
                  </button>
                </div>
              </div>

              {(trackedUpload.isActive || isDone) && (
                <div
                  role="progressbar"
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={isDone ? 100 : isProcessing ? 60 : 25}
                  aria-label="Resume extraction progress"
                  className="h-1.5 w-full rounded-full bg-surface overflow-hidden border border-line"
                >
                  {trackedUpload.isActive ? (
                    <div className="h-full bg-brand-accent srs-progress-indeterminate" />
                  ) : (
                    <div className="h-full w-full bg-success-text transition-[width] duration-300" />
                  )}
                </div>
              )}
            </div>
          );
        })()}

        {trackedUpload?.type === "batch" && trackedUpload.batch && (() => {
          const liveBatch = trackedUpload.batch;
          const progress = trackedUpload.progress;
          const batchActive = trackedUpload.isActive;
          const statusMeta = getBatchStatusMeta(liveBatch);
          const partialSuccess = isBatchPartialSuccess(liveBatch);
          const allFailed = !batchActive && liveBatch.done === 0 && liveBatch.failed > 0;

          return (
            <div className="rounded-lg border border-line bg-surface-subtle/60 p-4 space-y-3">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    {batchActive ? (
                      <FiLoader className="h-4 w-4 text-brand animate-spin shrink-0" aria-hidden="true" />
                    ) : partialSuccess ? (
                      <FiAlertTriangle className="h-4 w-4 text-warning-text shrink-0" aria-hidden="true" />
                    ) : allFailed ? (
                      <FiAlertCircle className="h-4 w-4 text-danger-text shrink-0" aria-hidden="true" />
                    ) : (
                      <FiCheckCircle className="h-4 w-4 text-success-text shrink-0" aria-hidden="true" />
                    )}
                    <h4 className="text-sm font-semibold text-ink">
                      {batchActive
                        ? liveBatch.processing > 0
                          ? "Processing batch"
                          : "Batch queued"
                        : partialSuccess
                          ? "Batch completed with failures"
                          : allFailed
                            ? "Batch failed"
                            : "Batch completed"}
                    </h4>
                    <Badge
                      variant={statusMeta.variant}
                      icon={batchActive ? FiLoader : undefined}
                      iconClassName={batchActive ? "animate-spin" : ""}
                    >
                      {statusMeta.label}
                    </Badge>
                    {batchActive && liveSyncActive && (
                      <span className="inline-flex items-center gap-1 text-[11px] font-medium text-brand">
                        <span className="h-1.5 w-1.5 rounded-full bg-brand animate-pulse" aria-hidden="true" />
                        Live
                      </span>
                    )}
                  </div>
                  <p className="mt-1 text-xs text-ink-secondary tabular-nums">
                    {batchActive
                      ? `${progress.settled} of ${progress.effectiveTotal} processed (${progress.percent}%) · Updating automatically`
                      : `Processed ${liveBatch.total} file(s).`}
                    {liveBatch.failed > 0 && (
                      <span className="font-medium text-danger-text">
                        {" "}{liveBatch.failed} failed.
                      </span>
                    )}
                  </p>
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  {onInspectBatch && liveBatch.batch_id && (
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      onClick={() => onInspectBatch(liveBatch.batch_id)}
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

              <div
                role="progressbar"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={batchActive ? progress.percent : 100}
                aria-label={`Batch processing progress ${batchActive ? progress.percent : 100}%`}
                className="h-1.5 w-full rounded-full bg-surface overflow-hidden border border-line"
              >
                {batchActive && progress.percent === 0 ? (
                  <div className="h-full bg-brand-accent srs-progress-indeterminate" />
                ) : (
                  <div
                    className="h-full bg-brand-accent transition-[width] duration-300 ease-[var(--ease-out)]"
                    style={{ width: `${batchActive ? progress.percent : 100}%` }}
                  />
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2 text-xs tabular-nums">
                <span className="font-medium text-ink-secondary">
                  {liveBatch.total} {liveBatch.total === 1 ? "file" : "files"}
                </span>
                {liveBatch.queued > 0 && (
                  <Badge variant="info">Queued: {liveBatch.queued}</Badge>
                )}
                {liveBatch.processing > 0 && (
                  <Badge variant="warning">Processing: {liveBatch.processing}</Badge>
                )}
                {liveBatch.done > 0 && (
                  <Badge variant="success">Completed: {liveBatch.done}</Badge>
                )}
                {liveBatch.failed > 0 && (
                  <Badge variant="danger">Failed: {liveBatch.failed}</Badge>
                )}
              </div>

              {Array.isArray(liveBatch.results) && liveBatch.results.length > 0 && (
                <ul
                  className="divide-y divide-line rounded-md border border-line bg-surface max-h-56 overflow-y-auto"
                  aria-label="Batch upload results"
                >
                  {liveBatch.results.map((item) => {
                    const meta = getResumeStatusMeta(item.status);
                    const itemInFlight = item.status === "queued" || item.status === "processing";
                    return (
                      <li
                        key={item.item_id ?? item.filename}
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
                        <div className="flex items-center gap-2 self-start sm:self-center shrink-0">
                          {item.deleted ? (
                            <Badge variant="neutral">Deleted</Badge>
                          ) : (
                            <>
                              {item.status === "done" && item.resume_id != null && onInspectResume && (
                                <Button
                                  type="button"
                                  variant="ghost"
                                  size="sm"
                                  onClick={() => onInspectResume(item.resume_id)}
                                >
                                  <FiEye className="h-3.5 w-3.5" aria-hidden="true" />
                                  View
                                </Button>
                              )}
                              <Badge
                                variant={meta.variant}
                                icon={itemInFlight ? FiLoader : undefined}
                                iconClassName={itemInFlight ? "animate-spin" : ""}
                              >
                                {meta.label}
                              </Badge>
                            </>
                          )}
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          );
        })()}
      </div>
    </div>
  );
}
