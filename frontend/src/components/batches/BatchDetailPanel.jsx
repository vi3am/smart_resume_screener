import { useCallback, useEffect, useId, useRef, useState } from "react";
import {
  FiAlertTriangle,
  FiEye,
  FiRefreshCw,
  FiRotateCcw,
  FiUpload,
  FiX,
} from "react-icons/fi";
import { retryBatchItem } from "../../api/batchesApi.js";
import { extractApiError } from "../../api/errorMessage.js";
import { useBatchPolling } from "../../hooks/useBatchPolling.js";
import {
  computeBatchProgress,
  didBatchAddCompletedWork,
  formatShortBatchId,
  getBatchItemStatusMeta,
  getBatchStatusMeta,
  isBatchActive,
  isBatchItemRetryable,
  isBatchPartialSuccess,
  normalizeBatch,
} from "../../utils/batchDomain.js";
import { formatJobDate } from "../../utils/jobDomain.js";
import {
  RESUME_FILE_ACCEPT_ATTRIBUTE,
  validateResumeSelection,
} from "../../utils/resumeUploadValidation.js";
import { canWriteJobs } from "../../utils/rolePermissions.js";
import { markScoringStale } from "../../utils/scoringState.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Badge from "../ui/Badge.jsx";
import Button from "../ui/Button.jsx";

const FOCUSABLE_SELECTOR = [
  'a[href]:not([tabindex="-1"])',
  'button:not(:disabled):not([tabindex="-1"])',
  'select:not(:disabled):not([tabindex="-1"])',
  'input:not(:disabled):not([tabindex="-1"])',
  'textarea:not(:disabled):not([tabindex="-1"])',
  '[tabindex]:not([tabindex="-1"])',
].join(", ");

function BatchDetailContent({
  jobId,
  batch: rawBatch,
  orgContext,
  sessionFileCache,
  liveSyncActive = false,
  titleId,
  closeButtonRef,
  onClose,
  onBatchUpdated,
  onCompletedWorkChanged,
  onInspectResume,
}) {
  const batch = normalizeBatch(rawBatch);
  const statusMeta = getBatchStatusMeta(batch);
  const progress = computeBatchProgress(batch);
  const active = isBatchActive(batch);
  const partialSuccess = isBatchPartialSuccess(batch);
  const writable = canWriteJobs(orgContext);

  const [retryingItemIds, setRetryingItemIds] = useState(() => new Set());
  const [itemErrors, setItemErrors] = useState({});
  const [statusAnnouncement, setStatusAnnouncement] = useState("");
  const [sawActive, setSawActive] = useState(active);
  const [retryFeedback, setRetryFeedback] = useState({ variant: "info", message: "" });

  if (active && !sawActive) {
    setSawActive(true);
  }
  const completionAnnouncement =
    !active && sawActive
      ? `Batch ${formatShortBatchId(batch.batch_id)} finished with status: ${statusMeta.label}.`
      : "";

  const retryingRef = useRef(new Set());
  const filePickerRef = useRef(null);
  const pendingRetryItemRef = useRef(null);
  const previousBatchRef = useRef(batch);

  useEffect(() => {
    previousBatchRef.current = batch;
  }, [batch]);

  const handlePolledData = useCallback(
    (nextRawBatch) => {
      const nextBatch = normalizeBatch(nextRawBatch);
      const prevBatch = previousBatchRef.current;

      onBatchUpdated?.(nextBatch);

      if (didBatchAddCompletedWork(prevBatch, nextBatch)) {
        markScoringStale(jobId);
        onCompletedWorkChanged?.();
      }
    },
    [jobId, onBatchUpdated, onCompletedWorkChanged],
  );

  const {
    isPolling,
    isFetching,
    pollError,
    pausedOnError,
    refreshNow,
    resumeIfActive,
  } = useBatchPolling({
    enabled: true,
    autoStart: !liveSyncActive,
    jobId,
    batch,
    onBatchData: handlePolledData,
  });

  async function executeItemRetry(item, file) {
    if (!item || !file || !isBatchItemRetryable(item, orgContext)) return;
    if (retryingRef.current.has(item.item_id)) return;

    const validation = validateResumeSelection([file], []);
    if (!validation.canSubmit) {
      const reason =
        validation.items[0]?.errors?.[0]
        || validation.batchErrors[0]
        || "Selected file is not a valid PDF or DOCX resume (max 5 MiB).";
      setItemErrors((prev) => ({ ...prev, [item.item_id]: reason }));
      return;
    }

    retryingRef.current.add(item.item_id);
    setRetryingItemIds(new Set(retryingRef.current));
    setItemErrors((prev) => {
      const next = { ...prev };
      delete next[item.item_id];
      return next;
    });
    setRetryFeedback({ variant: "info", message: "" });

    try {
      const updatedRaw = await retryBatchItem(jobId, batch.batch_id, item.item_id, file);
      const updatedBatch = normalizeBatch(updatedRaw);
      const updatedItem = updatedBatch.results.find((entry) => entry.item_id === item.item_id);

      onBatchUpdated?.(updatedBatch);
      resumeIfActive(updatedBatch);

      if (updatedItem && updatedItem.status !== "failed") {
        markScoringStale(jobId);
        onCompletedWorkChanged?.();
        const itemLabel = getBatchItemStatusMeta(updatedItem.status).label;
        const msg = `"${updatedItem.filename}" accepted for retry (status: ${itemLabel}).`;
        setRetryFeedback({ variant: "success", message: msg });
        setStatusAnnouncement(msg);
      } else {
        const reason =
          updatedItem?.failure_reason
          || "The server recorded this item as failed again.";
        setItemErrors((prev) => ({ ...prev, [item.item_id]: reason }));
        setRetryFeedback({
          variant: "warning",
          message: `Retry for "${item.filename}" did not queue: ${reason}`,
        });
      }
    } catch (error) {
      const parsed = extractApiError(
        error,
        `Unable to retry "${item.filename}" right now.`,
      );
      setItemErrors((prev) => ({ ...prev, [item.item_id]: parsed.message }));
    } finally {
      retryingRef.current.delete(item.item_id);
      setRetryingItemIds(new Set(retryingRef.current));
    }
  }

  function handleOpenRetryFilePicker(item) {
    pendingRetryItemRef.current = item;
    filePickerRef.current?.click();
  }

  function handleRetryFileSelected(event) {
    const file = event.target.files?.[0];
    if (event.target) {
      event.target.value = "";
    }
    const targetItem = pendingRetryItemRef.current;
    pendingRetryItemRef.current = null;
    if (file && targetItem) {
      void executeItemRetry(targetItem, file);
    }
  }

  return (
    <div className="flex h-full flex-col bg-surface">
      <input
        ref={filePickerRef}
        type="file"
        accept={RESUME_FILE_ACCEPT_ATTRIBUTE}
        onChange={handleRetryFileSelected}
        className="sr-only"
        aria-label="Choose a PDF or DOCX file to retry the failed batch item"
      />

      {/* Drawer Header */}
      <div className="px-5 py-4 border-b border-line flex items-start justify-between gap-3 shrink-0">
        <div className="min-w-0 space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <h2 id={titleId} className="text-base font-bold text-ink font-mono break-all">
              Batch {formatShortBatchId(batch.batch_id)}
            </h2>
            <Badge variant={statusMeta.variant}>{statusMeta.label}</Badge>
          </div>
          <p className="text-xs text-ink-muted">
            Created {formatJobDate(batch.created_at)} · ID: <span className="font-mono break-all">{batch.batch_id}</span>
          </p>
        </div>

        <button
          ref={closeButtonRef}
          type="button"
          onClick={onClose}
          aria-label="Close batch details"
          className="min-h-10 min-w-10 -mr-2 -mt-1 inline-flex items-center justify-center rounded-md text-ink-muted hover:text-ink hover:bg-surface-subtle transition-colors shrink-0"
        >
          <FiX className="h-5 w-5" aria-hidden="true" />
        </button>
      </div>

      {/* Scrollable Body */}
      <div className="flex-1 overflow-y-auto overscroll-contain p-5 space-y-5">
        {/* Progress & Polling Summary */}
        <div className="rounded-lg border border-line bg-surface-subtle/50 p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="font-semibold text-ink tabular-nums">
                {progress.settled} of {progress.effectiveTotal} settled ({progress.percent}%)
              </span>
              {(isPolling || (liveSyncActive && active)) && (
                <Badge variant="info">Auto-refreshing</Badge>
              )}
              {!active && (
                <Badge variant="neutral">Monitoring complete</Badge>
              )}
            </div>

            <Button
              type="button"
              variant="secondary"
              size="sm"
              loading={isFetching}
              loadingLabel="Refreshing..."
              onClick={() => void refreshNow()}
            >
              <FiRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Refresh
            </Button>
          </div>

          <div
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={progress.percent}
            aria-label={`Batch progress ${progress.percent}%`}
            className="h-2 w-full rounded-full bg-surface overflow-hidden border border-line"
          >
            <div
              className="h-full bg-brand-accent transition-[width] duration-200"
              style={{ width: `${progress.percent}%` }}
            />
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs tabular-nums">
            <span className="font-medium text-ink-secondary">
              {batch.total} {batch.total === 1 ? "file" : "files"}
            </span>
            <Badge variant="success">Completed: {batch.done}</Badge>
            <Badge variant="info">Queued: {batch.queued}</Badge>
            <Badge variant="warning">Processing: {batch.processing}</Badge>
            <Badge variant="danger">Failed: {batch.failed}</Badge>
          </div>

          <p className="text-xs text-ink-muted leading-relaxed">{statusMeta.description}</p>
        </div>

        {partialSuccess && (
          <GlobalNoticeBanner
            variant="warning"
            title="Batch partially completed"
            message={`${batch.done} file(s) completed successfully, while ${batch.failed} file(s) failed. Inspect failed rows below to see each reason or retry with a valid file.`}
          />
        )}

        {pollError && (
          <GlobalNoticeBanner
            variant="error"
            title={pausedOnError ? "Automatic monitoring paused" : "Refresh error"}
            message={
              pausedOnError
                ? `${pollError} Automatic polling stopped after repeated errors. Click Refresh to check status again.`
                : pollError
            }
            action={
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => void refreshNow()}
              >
                <FiRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                Retry refresh
              </Button>
            }
          />
        )}

        {retryFeedback.message && (
          <GlobalNoticeBanner
            variant={retryFeedback.variant}
            message={retryFeedback.message}
            onDismiss={() => setRetryFeedback({ variant: "info", message: "" })}
          />
        )}

        <span role="status" aria-live="polite" className="sr-only">
          {statusAnnouncement || completionAnnouncement}
        </span>

        {!writable && batch.failed > 0 && (
          <GlobalNoticeBanner
            variant="info"
            title="Read-only batch view"
            message="Retrying failed batch items requires recruiter, admin, or owner permissions in an active organization."
          />
        )}

        {writable && batch.failed > 0 && (
          <p className="text-xs text-ink-muted leading-relaxed">
            Because uploaded files are deleted after processing or failure for privacy, retrying a failed item requires submitting a PDF or DOCX file again.
          </p>
        )}

        {/* Per-File Items */}
        <div className="space-y-2.5">
          <h3 className="text-xs font-semibold text-ink-secondary">
            Files in this batch ({batch.results.length})
          </h3>

          {batch.results.length === 0 ? (
            <p className="text-xs text-ink-muted rounded-lg border border-line p-4">
              No individual item records were returned for this batch.
            </p>
          ) : (
            <ul className="divide-y divide-line rounded-lg border border-line bg-surface">
              {batch.results.map((item) => {
                const itemMeta = getBatchItemStatusMeta(item.status);
                const retryable = isBatchItemRetryable(item, orgContext);
                const isRetrying = retryingItemIds.has(item.item_id);
                const cachedFile = sessionFileCache?.get(item.filename) ?? null;
                const itemError = itemErrors[item.item_id];

                return (
                  <li key={item.item_id} className="p-4 space-y-2.5">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0 flex-1 space-y-1">
                        <p className="text-sm font-semibold text-ink break-words">
                          {item.filename}
                        </p>
                        <div className="flex flex-wrap items-center gap-2 text-xs text-ink-muted">
                          <span className="font-mono tabular-nums">Item #{item.item_id}</span>
                          {item.resume_id !== null && (
                            <span className="font-mono tabular-nums">
                              Resume #{item.resume_id}
                            </span>
                          )}
                        </div>
                      </div>
                      <Badge variant={itemMeta.variant} className="shrink-0">
                        {itemMeta.label}
                      </Badge>
                    </div>

                    {item.failure_reason && (
                      <div className="rounded-md border border-danger-border bg-danger-bg px-3 py-2 text-xs text-danger-text flex items-start gap-2">
                        <FiAlertTriangle className="h-3.5 w-3.5 mt-0.5 shrink-0" aria-hidden="true" />
                        <span className="leading-snug break-words">{item.failure_reason}</span>
                      </div>
                    )}

                    {itemError && (
                      <p role="alert" className="text-xs font-medium text-danger-text leading-snug">
                        {itemError}
                      </p>
                    )}

                    <div className="flex flex-wrap items-center gap-2 pt-0.5">
                      {item.resume_id !== null && onInspectResume && (
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          onClick={() => {
                            onClose?.();
                            onInspectResume(item.resume_id);
                          }}
                        >
                          <FiEye className="h-3.5 w-3.5" aria-hidden="true" />
                          Inspect resume
                        </Button>
                      )}

                      {retryable && cachedFile && (
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          loading={isRetrying}
                          loadingLabel="Retrying..."
                          onClick={() => void executeItemRetry(item, cachedFile)}
                        >
                          <FiRotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                          Retry same file
                        </Button>
                      )}

                      {retryable && (
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          disabled={isRetrying}
                          loading={!cachedFile && isRetrying}
                          loadingLabel="Retrying..."
                          onClick={() => handleOpenRetryFilePicker(item)}
                        >
                          <FiUpload className="h-3.5 w-3.5" aria-hidden="true" />
                          {cachedFile ? "Choose replacement file" : "Select file to retry"}
                        </Button>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}

export default function BatchDetailPanel({
  open,
  jobId,
  batch,
  orgContext,
  sessionFileCache,
  liveSyncActive = false,
  onClose,
  onBatchUpdated,
  onCompletedWorkChanged,
  onInspectResume,
}) {
  const titleId = useId();
  const drawerRef = useRef(null);
  const closeButtonRef = useRef(null);
  const onCloseRef = useRef(onClose);
  const isOpen = Boolean(open && batch);

  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    if (!isOpen) return undefined;

    const previouslyFocused = document.activeElement;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeButtonRef.current?.focus();

    function handleKeyDown(event) {
      if (event.key === "Escape") {
        event.preventDefault();
        onCloseRef.current?.();
        return;
      }

      if (event.key !== "Tab" || !drawerRef.current) return;

      const focusable = Array.from(
        drawerRef.current.querySelectorAll(FOCUSABLE_SELECTOR),
      );
      if (focusable.length === 0) return;

      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const active = document.activeElement;

      if (event.shiftKey) {
        if (active === first || !drawerRef.current.contains(active)) {
          event.preventDefault();
          last.focus();
        }
      } else if (active === last || !drawerRef.current.contains(active)) {
        event.preventDefault();
        first.focus();
      }
    }

    document.addEventListener("keydown", handleKeyDown);

    return () => {
      document.body.style.overflow = previousOverflow;
      document.removeEventListener("keydown", handleKeyDown);
      if (previouslyFocused && typeof previouslyFocused.focus === "function") {
        previouslyFocused.focus();
      }
    };
  }, [isOpen]);

  if (!open || !batch) return null;

  return (
    <div
      className="fixed inset-0 z-[var(--z-modal)] flex justify-end"
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
    >
      <div
        className="modal-backdrop fixed inset-0 bg-slate-900/40 backdrop-blur-[2px]"
        aria-hidden="true"
        onClick={() => onClose?.()}
      />
      <aside
        ref={drawerRef}
        className="drawer-panel-right relative z-10 w-full max-w-xl h-full border-l border-line shadow-[var(--shadow-drawer)]"
      >
        <BatchDetailContent
          key={batch.batch_id}
          jobId={jobId}
          batch={batch}
          orgContext={orgContext}
          sessionFileCache={sessionFileCache}
          liveSyncActive={liveSyncActive}
          titleId={titleId}
          closeButtonRef={closeButtonRef}
          onClose={onClose}
          onBatchUpdated={onBatchUpdated}
          onCompletedWorkChanged={onCompletedWorkChanged}
          onInspectResume={onInspectResume}
        />
      </aside>
    </div>
  );
}
