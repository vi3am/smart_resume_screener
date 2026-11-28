import {
  FiEye,
  FiLayers,
  FiRefreshCw,
} from "react-icons/fi";
import {
  computeBatchProgress,
  formatShortBatchId,
  getBatchStatusMeta,
  isBatchActive,
  normalizeBatch,
} from "../../utils/batchDomain.js";
import { formatJobDate } from "../../utils/jobDomain.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Badge from "../ui/Badge.jsx";
import Button from "../ui/Button.jsx";
import EmptyState from "../ui/EmptyState.jsx";
import Skeleton from "../ui/Skeleton.jsx";

export default function BatchHistoryPanel({
  batches = [],
  loading = false,
  refreshing = false,
  liveSyncActive = false,
  error = "",
  onRefresh,
  onSelectBatch,
}) {
  const normalizedBatches = batches.map(normalizeBatch);
  const activeCount = normalizedBatches.filter(isBatchActive).length;

  return (
    <div className="surface-card overflow-hidden">
      <div className="px-5 py-4 border-b border-line flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="space-y-1 min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold text-ink">Upload batches</h3>
            {!loading && !error && (
              <span className="text-xs font-medium text-ink-muted tabular-nums">
                · {normalizedBatches.length} recent
              </span>
            )}
            {!loading && !error && activeCount > 0 && (
              <Badge variant="info" className="tabular-nums">
                {liveSyncActive && (
                  <span className="h-1.5 w-1.5 rounded-full bg-info-text animate-pulse" aria-hidden="true" />
                )}
                {activeCount} active
              </Badge>
            )}
          </div>
          <p className="text-xs text-ink-muted">
            Monitor recent upload batches for this job, inspect per-file outcomes, and retry eligible failed files.
          </p>
        </div>

        <Button
          type="button"
          variant="secondary"
          size="sm"
          loading={refreshing}
          loadingLabel="Refreshing..."
          disabled={loading}
          onClick={onRefresh}
          className="self-start sm:self-center shrink-0"
        >
          <FiRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          Refresh batches
        </Button>
      </div>

      {error ? (
        <div className="p-5">
          <GlobalNoticeBanner
            variant="error"
            title="Unable to load upload batches"
            message={error}
            action={
              <Button type="button" variant="secondary" size="sm" onClick={onRefresh}>
                <FiRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                Retry
              </Button>
            }
          />
        </div>
      ) : loading ? (
        <div className="divide-y divide-line">
          {[0, 1].map((row) => (
            <div key={row} className="p-5 flex items-center justify-between gap-4">
              <div className="space-y-2 flex-1">
                <Skeleton className="h-4 w-44" label={row === 0 ? "Loading upload batches" : undefined} />
                <Skeleton className="h-3 w-64 max-w-full" />
              </div>
              <Skeleton className="h-8 w-24" />
            </div>
          ))}
        </div>
      ) : normalizedBatches.length === 0 ? (
        <EmptyState
          icon={FiLayers}
          rivePreset="empty-batches"
          title="No upload batches yet"
          description="Each single or multi-file resume upload creates a tracked batch here."
          className="border-0 shadow-none rounded-none"
        />
      ) : (
        <ul className="divide-y divide-line" aria-label="Recent upload batches">
          {normalizedBatches.map((batch) => {
            const statusMeta = getBatchStatusMeta(batch);
            const progress = computeBatchProgress(batch);
            const active = isBatchActive(batch);

            return (
              <li
                key={batch.batch_id}
                className="px-5 py-4 hover:bg-surface-hover transition-colors flex flex-col md:flex-row md:items-center justify-between gap-3"
              >
                <div className="min-w-0 flex-1 space-y-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className="font-mono text-xs font-semibold text-ink"
                      title={batch.batch_id}
                    >
                      Batch {formatShortBatchId(batch.batch_id)}
                    </span>
                    <Badge variant={statusMeta.variant}>{statusMeta.label}</Badge>
                    <span className="text-xs text-ink-muted whitespace-nowrap">
                      {formatJobDate(batch.created_at)}
                    </span>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 text-xs tabular-nums">
                    <span className="font-medium text-ink-secondary">
                      {batch.total} {batch.total === 1 ? "file" : "files"}
                    </span>
                    {batch.done > 0 && <Badge variant="success">Completed: {batch.done}</Badge>}
                    {batch.queued > 0 && <Badge variant="info">Queued: {batch.queued}</Badge>}
                    {batch.processing > 0 && (
                      <Badge variant="warning">Processing: {batch.processing}</Badge>
                    )}
                    {batch.failed > 0 && <Badge variant="danger">Failed: {batch.failed}</Badge>}
                  </div>

                  {active && progress.effectiveTotal > 0 && (
                    <div className="max-w-sm space-y-1">
                      <div className="flex items-center justify-between text-[11px] text-ink-muted tabular-nums">
                        <span>
                          {progress.settled} of {progress.effectiveTotal} settled
                        </span>
                        <span>{progress.percent}%</span>
                      </div>
                      <div
                        role="progressbar"
                        aria-valuemin={0}
                        aria-valuemax={100}
                        aria-valuenow={progress.percent}
                        aria-label={`Batch ${formatShortBatchId(batch.batch_id)} progress ${progress.percent}%`}
                        className="h-1.5 w-full rounded-full bg-surface-subtle overflow-hidden"
                      >
                        {progress.percent === 0 ? (
                          <div className="h-full bg-brand-accent srs-progress-indeterminate" />
                        ) : (
                          <div
                            className="h-full rounded-full bg-brand-accent transition-[width] duration-300 ease-[var(--ease-out)]"
                            style={{ width: `${progress.percent}%` }}
                          />
                        )}
                      </div>
                    </div>
                  )}
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() => onSelectBatch?.(batch.batch_id)}
                    aria-label={`Inspect batch ${formatShortBatchId(batch.batch_id)}`}
                  >
                    <FiEye className="h-3.5 w-3.5" aria-hidden="true" />
                    Inspect batch
                  </Button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
