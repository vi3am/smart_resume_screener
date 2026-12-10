import { useCallback, useEffect, useId, useRef, useState } from "react";
import {
  FiAlertCircle,
  FiLayers,
  FiLoader,
  FiRefreshCw,
  FiUpload,
  FiX,
} from "react-icons/fi";
import { toast } from "sonner";
import { getBatchProgress, retryBatchItem } from "../../api/batchesApi.js";
import { extractApiError } from "../../api/errorMessage.js";
import {
  computeBatchProgress,
  formatShortBatchId,
  getBatchItemStatusMeta,
  getBatchStatusMeta,
  isBatchItemRetryable,
  normalizeBatch,
} from "../../utils/batchDomain.js";
import { formatJobDate } from "../../utils/jobDomain.js";
import {
  RESUME_FILE_ACCEPT_ATTRIBUTE,
  validateResumeSelection,
} from "../../utils/resumeUploadValidation.js";
import { markScoringStale } from "../../utils/scoringState.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Badge from "../ui/Badge.jsx";
import Button from "../ui/Button.jsx";
import EmptyState from "../ui/EmptyState.jsx";
import Skeleton from "../ui/Skeleton.jsx";

const FOCUSABLE_SELECTOR = [
  'a[href]:not([tabindex="-1"])',
  'button:not(:disabled):not([tabindex="-1"])',
  'select:not(:disabled):not([tabindex="-1"])',
  'input:not(:disabled):not([tabindex="-1"])',
  'textarea:not(:disabled):not([tabindex="-1"])',
  '[tabindex]:not([tabindex="-1"])',
].join(", ");

function BatchDetailBody({
  jobId,
  batchId,
  batches,
  orgContext,
  onSelectBatchId,
  onBatchUpdated,
  onRetrySuccess,
  onRefreshBatches,
  onBusyChange,
}) {
  const [detailState, setDetailState] = useState({
    batchId: null,
    batch: null,
    error: "",
  });
  const [reloadToken, setReloadToken] = useState(0);
  const [retryingItemId, setRetryingItemId] = useState(null);
  const [retryError, setRetryError] = useState("");
  const fileInputRef = useRef(null);
  const pendingRetryItemRef = useRef(null);

  const selectedBatchId =
    batchId || (Array.isArray(batches) && batches.length > 0 ? batches[0].batch_id : null);

  const liveBatch = batches.find((b) => b.batch_id === selectedBatchId) ?? null;
  const detailLoading = Boolean(
    selectedBatchId && !liveBatch && detailState.batchId !== `${selectedBatchId}:${reloadToken}`,
  );
  const activeBatchRaw = liveBatch
    ?? (detailState.batchId === `${selectedBatchId}:${reloadToken}` ? detailState.batch : null);
  const activeBatch = activeBatchRaw ? normalizeBatch(activeBatchRaw) : null;
  const progress = activeBatch ? computeBatchProgress(activeBatch) : null;

  useEffect(() => {
    onBusyChange?.(retryingItemId !== null);
  }, [retryingItemId, onBusyChange]);

  useEffect(() => {
    if (!jobId || !selectedBatchId) return undefined;
    let cancelled = false;
    const key = `${selectedBatchId}:${reloadToken}`;

    getBatchProgress(jobId, selectedBatchId)
      .then((data) => {
        if (cancelled) return;
        setDetailState({ batchId: key, batch: data, error: "" });
        onBatchUpdated?.(data);
      })
      .catch((err) => {
        if (cancelled) return;
        const parsed = extractApiError(err, "Unable to load batch details.");
        setDetailState((prev) => ({
          batchId: key,
          batch: prev.batchId === key ? prev.batch : null,
          error: parsed.message,
        }));
      });

    return () => {
      cancelled = true;
    };
  }, [jobId, selectedBatchId, reloadToken, onBatchUpdated]);

  function triggerRetryFilePicker(item) {
    if (!item || retryingItemId !== null) return;
    pendingRetryItemRef.current = item;
    setRetryError("");
    fileInputRef.current?.click();
  }

  async function handleFileSelected(event) {
    const file = event.target?.files?.[0];
    if (event.target) {
      event.target.value = "";
    }
    const item = pendingRetryItemRef.current;
    pendingRetryItemRef.current = null;
    if (!file || !item || !selectedBatchId) return;

    const selection = validateResumeSelection([file]);
    const validationError =
      selection.batchErrors[0] || selection.items[0]?.errors?.[0] || "";
    if (!selection.canSubmit || validationError) {
      setRetryError(validationError || "Selected file cannot be uploaded.");
      return;
    }

    setRetryingItemId(item.item_id);
    setRetryError("");
    try {
      const updated = await retryBatchItem(jobId, selectedBatchId, item.item_id, file);
      markScoringStale(jobId);
      if (updated?.batch_id) {
        setDetailState({
          batchId: `${selectedBatchId}:${reloadToken}`,
          batch: updated,
          error: "",
        });
        onBatchUpdated?.(updated);
      } else {
        setReloadToken((t) => t + 1);
      }
      const retriedItem = Array.isArray(updated?.results)
        ? updated.results.find((entry) => entry.item_id === item.item_id)
        : null;
      if (retriedItem?.status === "failed") {
        const failureMsg =
          retriedItem.failure_reason || `Retry failed for "${item.filename}".`;
        setRetryError(failureMsg);
        toast.error(failureMsg);
      } else {
        toast.success(`Retried "${item.filename}" with ${file.name}.`);
        onRetrySuccess?.();
      }
    } catch (err) {
      const parsed = extractApiError(err, "Unable to retry this resume upload.");
      setRetryError(parsed.message);
    } finally {
      setRetryingItemId(null);
    }
  }

  return (
    <div className="flex-1 overflow-y-auto px-5 py-4 space-y-5">
      <input
        ref={fileInputRef}
        type="file"
        accept={RESUME_FILE_ACCEPT_ATTRIBUTE}
        onChange={handleFileSelected}
        className="sr-only"
        aria-label="Choose replacement resume file for retry"
      />

      {batches.length === 0 ? (
        <EmptyState
          icon={FiLayers}
          title="No upload batches yet"
          description="Batch uploads will appear here so you can monitor background extraction or retry failed files."
          className="border-0 shadow-none"
        />
      ) : (
        <>
          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-ink-muted">
                Recent batches ({batches.length})
              </h3>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => {
                  onRefreshBatches?.();
                  setReloadToken((t) => t + 1);
                }}
              >
                <FiRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                Refresh
              </Button>
            </div>
            <ul className="space-y-1.5 max-h-44 overflow-y-auto" aria-label="Upload batch list">
              {batches.map((raw) => {
                const normalized = normalizeBatch(raw);
                const meta = getBatchStatusMeta(normalized);
                const isActive = normalized.batch_id === selectedBatchId;
                return (
                  <li key={normalized.batch_id}>
                    <button
                      type="button"
                      onClick={() => {
                        setRetryError("");
                        onSelectBatchId?.(normalized.batch_id);
                      }}
                      className={`w-full text-left rounded-lg border px-3 py-2 flex items-center justify-between gap-2 transition-colors ${
                        isActive
                          ? "border-brand bg-brand-soft/60"
                          : "border-line bg-surface hover:bg-surface-hover"
                      }`}
                    >
                      <div className="min-w-0">
                        <p className="text-xs font-semibold text-ink font-mono">
                          Batch {formatShortBatchId(normalized.batch_id)}
                        </p>
                        <p className="text-[11px] text-ink-muted tabular-nums">
                          {normalized.done}/{normalized.total} done
                          {normalized.failed > 0 ? ` · ${normalized.failed} failed` : ""}
                          {normalized.created_at ? ` · ${formatJobDate(normalized.created_at)}` : ""}
                        </p>
                      </div>
                      <Badge variant={meta.variant}>{meta.label}</Badge>
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>

          {selectedBatchId && (
            <div className="space-y-3 pt-2 border-t border-line">
              {detailState.error && (
                <GlobalNoticeBanner
                  variant="error"
                  title="Could not load batch details"
                  message={detailState.error}
                  onDismiss={() => setDetailState((p) => ({ ...p, error: "" }))}
                />
              )}

              {retryError && (
                <GlobalNoticeBanner
                  variant="error"
                  title="Retry failed"
                  message={retryError}
                  onDismiss={() => setRetryError("")}
                />
              )}

              {detailLoading && !activeBatch ? (
                <div className="space-y-2">
                  <Skeleton className="h-4 w-40" />
                  <Skeleton className="h-12 w-full" />
                  <Skeleton className="h-12 w-full" />
                </div>
              ) : activeBatch ? (
                <>
                  <div className="rounded-lg border border-line bg-surface-subtle/50 p-3.5 space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-ink font-mono">
                        {formatShortBatchId(activeBatch.batch_id)}
                      </span>
                      <Badge variant={getBatchStatusMeta(activeBatch).variant}>
                        {getBatchStatusMeta(activeBatch).label}
                      </Badge>
                    </div>
                    {progress && (
                      <div className="space-y-1">
                        <div className="flex justify-between text-[11px] text-ink-secondary tabular-nums">
                          <span>
                            {progress.settled} of {progress.effectiveTotal} settled
                          </span>
                          <span>{progress.percent}%</span>
                        </div>
                        <div className="h-1.5 w-full rounded-full bg-surface overflow-hidden border border-line">
                          <div
                            className="h-full bg-brand-accent transition-[width] duration-300"
                            style={{ width: `${progress.percent}%` }}
                          />
                        </div>
                      </div>
                    )}
                  </div>

                  <div className="space-y-2">
                    <h4 className="text-xs font-semibold text-ink-muted">
                      Batch items ({activeBatch.results.length})
                    </h4>
                    {activeBatch.results.length === 0 ? (
                      <p className="text-xs text-ink-muted">
                        Detailed item list is loading or unavailable.
                      </p>
                    ) : (
                      <ul className="divide-y divide-line rounded-lg border border-line bg-surface">
                        {activeBatch.results.map((item) => {
                          const itemMeta = getBatchItemStatusMeta(item.status);
                          const canRetry = isBatchItemRetryable(item, orgContext);
                          const isRetrying = retryingItemId === item.item_id;
                          return (
                            <li
                              key={item.item_id ?? item.filename}
                              className="p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs"
                            >
                              <div className="min-w-0 flex-1 space-y-0.5">
                                <p className="font-medium text-ink break-words">
                                  {item.filename}
                                </p>
                                {item.failure_reason && (
                                  <p className="text-danger-text flex items-start gap-1 leading-snug">
                                    <FiAlertCircle className="h-3.5 w-3.5 mt-0.5 shrink-0" aria-hidden="true" />
                                    <span>{item.failure_reason}</span>
                                  </p>
                                )}
                              </div>
                              <div className="flex items-center gap-2 shrink-0 self-start sm:self-center">
                                <Badge
                                  variant={itemMeta.variant}
                                  icon={item.status === "processing" ? FiLoader : undefined}
                                  iconClassName={item.status === "processing" ? "animate-spin" : ""}
                                >
                                  {itemMeta.label}
                                </Badge>
                                {canRetry && (
                                  <Button
                                    type="button"
                                    variant="secondary"
                                    size="sm"
                                    loading={isRetrying}
                                    loadingLabel="Retrying..."
                                    disabled={retryingItemId !== null}
                                    onClick={() => triggerRetryFilePicker(item)}
                                  >
                                    <FiUpload className="h-3.5 w-3.5" aria-hidden="true" />
                                    Retry with file
                                  </Button>
                                )}
                              </div>
                            </li>
                          );
                        })}
                      </ul>
                    )}
                  </div>
                </>
              ) : null}
            </div>
          )}
        </>
      )}
    </div>
  );
}

export default function BatchMonitorDrawer({
  open,
  jobId,
  batchId,
  batches = [],
  orgContext,
  onSelectBatchId,
  onBatchUpdated,
  onRetrySuccess,
  onRefreshBatches,
  onClose,
}) {
  const titleId = useId();
  const drawerRef = useRef(null);
  const closeButtonRef = useRef(null);
  const onCloseRef = useRef(onClose);
  const busyRef = useRef(false);

  const handleBusyChange = useCallback((nextBusy) => {
    busyRef.current = nextBusy;
  }, []);

  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    if (!open) return undefined;

    const previouslyFocused = document.activeElement;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeButtonRef.current?.focus();

    function handleKeyDown(event) {
      if (event.key === "Escape") {
        if (!busyRef.current) {
          event.preventDefault();
          onCloseRef.current?.();
        }
        return;
      }

      if (event.key !== "Tab" || !drawerRef.current) return;
      const focusable = Array.from(drawerRef.current.querySelectorAll(FOCUSABLE_SELECTOR));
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
  }, [open]);

  if (!open) return null;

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
        onClick={() => {
          if (!busyRef.current) onClose?.();
        }}
      />
      <aside
        ref={drawerRef}
        className="drawer-panel-right relative z-10 w-full max-w-xl h-full bg-surface border-l border-line shadow-[var(--shadow-drawer)] flex flex-col"
      >
        <div className="px-5 py-4 border-b border-line flex items-center justify-between gap-3">
          <div className="min-w-0">
            <h2 id={titleId} className="text-base font-bold text-ink">
              Upload batches
            </h2>
            <p className="text-xs text-ink-muted mt-0.5">
              Inspect batch extraction progress and retry failed resume uploads.
            </p>
          </div>
          <button
            ref={closeButtonRef}
            type="button"
            onClick={() => {
              if (!busyRef.current) onClose?.();
            }}
            aria-label="Close upload batches drawer"
            className="min-h-9 min-w-9 inline-flex items-center justify-center rounded-md text-ink-muted hover:text-ink hover:bg-surface-subtle transition-colors"
          >
            <FiX className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <BatchDetailBody
          jobId={jobId}
          batchId={batchId}
          batches={batches}
          orgContext={orgContext}
          onSelectBatchId={onSelectBatchId}
          onBatchUpdated={onBatchUpdated}
          onRetrySuccess={onRetrySuccess}
          onRefreshBatches={onRefreshBatches}
          onBusyChange={handleBusyChange}
        />
      </aside>
    </div>
  );
}
