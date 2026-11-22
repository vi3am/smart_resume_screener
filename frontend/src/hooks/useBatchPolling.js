import { useCallback, useEffect, useRef, useState } from "react";
import { getBatchProgress } from "../api/batchesApi.js";
import { extractApiError } from "../api/errorMessage.js";
import { isBatchActive } from "../utils/batchDomain.js";
import { createBatchPoller } from "../utils/batchPolling.js";

/**
 * React hook wrapping the bounded adaptive batch poller with document visibility
 * handling and automatic cleanup on unmount or batch change.
 */
export function useBatchPolling({
  enabled,
  jobId,
  batch,
  onBatchData,
}) {
  const batchId = batch?.batch_id || "";
  const active = Boolean(enabled && jobId && batchId && isBatchActive(batch));

  const [pollStatus, setPollStatus] = useState({
    fetching: false,
    error: "",
    pausedOnError: false,
    consecutiveErrors: 0,
  });

  const pollerRef = useRef(null);
  const onBatchDataRef = useRef(onBatchData);
  const initialBatchRef = useRef(batch);

  useEffect(() => {
    onBatchDataRef.current = onBatchData;
  }, [onBatchData]);

  useEffect(() => {
    initialBatchRef.current = batch;
  }, [batch]);

  useEffect(() => {
    if (!enabled || !jobId || !batchId) {
      pollerRef.current?.stop();
      pollerRef.current = null;
      return undefined;
    }

    const poller = createBatchPoller({
      fetchBatch: () => getBatchProgress(jobId, batchId),
      isActive: isBatchActive,
      isDocumentHidden: () =>
        typeof document !== "undefined" && document.visibilityState === "hidden",
      onData: (nextBatch) => {
        setPollStatus({
          fetching: false,
          error: "",
          pausedOnError: false,
          consecutiveErrors: 0,
        });
        onBatchDataRef.current?.(nextBatch);
      },
      onError: (error, info) => {
        const parsed = extractApiError(
          error,
          "Unable to refresh batch progress right now.",
        );
        setPollStatus({
          fetching: false,
          error: parsed.message,
          pausedOnError: info.pausedOnError,
          consecutiveErrors: info.consecutiveErrors,
        });
      },
    });

    pollerRef.current = poller;
    poller.start(initialBatchRef.current);

    function handleVisibility() {
      void poller.handleVisibilityChange();
    }

    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", handleVisibility);
    }

    return () => {
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", handleVisibility);
      }
      poller.stop();
      if (pollerRef.current === poller) {
        pollerRef.current = null;
      }
    };
  }, [enabled, jobId, batchId]);

  const refreshNow = useCallback(async () => {
    if (!pollerRef.current) return null;
    setPollStatus((prev) => ({ ...prev, fetching: true, error: "" }));
    const data = await pollerRef.current.refreshNow();
    setPollStatus((prev) => ({ ...prev, fetching: false }));
    return data;
  }, []);

  const resumeIfActive = useCallback((updatedBatch) => {
    if (!pollerRef.current) return;
    if (isBatchActive(updatedBatch)) {
      pollerRef.current.start(updatedBatch);
    } else {
      pollerRef.current.stop();
    }
  }, []);

  return {
    isPolling: active && !pollStatus.pausedOnError,
    isFetching: pollStatus.fetching,
    pollError: pollStatus.error,
    pausedOnError: pollStatus.pausedOnError,
    consecutiveErrors: pollStatus.consecutiveErrors,
    refreshNow,
    resumeIfActive,
  };
}
