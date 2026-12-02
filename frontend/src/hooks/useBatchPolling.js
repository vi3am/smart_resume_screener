import { useCallback, useEffect, useRef, useState } from "react";
import { getBatchProgress } from "../api/batchesApi.js";
import { extractApiError } from "../api/errorMessage.js";
import { isBatchActive } from "../utils/batchDomain.js";
import { createBatchPoller } from "../utils/batchPolling.js";

const EMPTY_POLL_STATUS = {
  fetching: false,
  error: "",
  pausedOnError: false,
  consecutiveErrors: 0,
};

/**
 * React hook wrapping the bounded adaptive batch poller with document visibility
 * handling and automatic cleanup on unmount or batch change.
 */
export function useBatchPolling({
  enabled,
  autoStart = true,
  jobId,
  batch,
  onBatchData,
}) {
  const batchId = batch?.batch_id || "";
  const active = Boolean(enabled && jobId && batchId && isBatchActive(batch));
  const pollKey = `${Boolean(enabled)}:${jobId || ""}:${batchId}`;

  const [pollState, setPollState] = useState({
    key: pollKey,
    ...EMPTY_POLL_STATUS,
  });

  const pollerRef = useRef(null);
  const onBatchDataRef = useRef(onBatchData);
  const initialBatchRef = useRef(batch);
  const autoStartRef = useRef(autoStart);

  useEffect(() => {
    onBatchDataRef.current = onBatchData;
  }, [onBatchData]);

  useEffect(() => {
    initialBatchRef.current = batch;
  }, [batch]);

  useEffect(() => {
    autoStartRef.current = autoStart;
  }, [autoStart]);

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
      baseIntervalMs: 2000,
      onData: (nextBatch) => {
        setPollState({
          key: pollKey,
          ...EMPTY_POLL_STATUS,
        });
        onBatchDataRef.current?.(nextBatch);
      },
      onError: (error, info) => {
        const parsed = extractApiError(
          error,
          "Unable to refresh batch progress right now.",
        );
        setPollState({
          key: pollKey,
          fetching: false,
          error: parsed.message,
          pausedOnError: info.pausedOnError,
          consecutiveErrors: info.consecutiveErrors,
        });
      },
    });

    pollerRef.current = poller;
    if (autoStartRef.current) {
      poller.start(initialBatchRef.current);
    }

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
  }, [enabled, jobId, batchId, pollKey]);

  useEffect(() => {
    const poller = pollerRef.current;
    if (!enabled || !jobId || !batchId || !poller) {
      return;
    }
    if (autoStart) {
      if (isBatchActive(initialBatchRef.current) && !poller.isRunning()) {
        poller.start(initialBatchRef.current);
      }
    } else if (poller.isRunning()) {
      poller.stop();
    }
  }, [autoStart, enabled, jobId, batchId]);

  const refreshNow = useCallback(async () => {
    if (!pollerRef.current) return null;
    setPollState((prev) => ({
      ...(prev.key === pollKey ? prev : { key: pollKey, ...EMPTY_POLL_STATUS }),
      fetching: true,
      error: "",
    }));
    const data = await pollerRef.current.refreshNow({
      resumeLoop: Boolean(autoStartRef.current),
    });
    setPollState((prev) => ({
      ...(prev.key === pollKey ? prev : { key: pollKey, ...EMPTY_POLL_STATUS }),
      fetching: false,
    }));
    return data;
  }, [pollKey]);

  const resumeIfActive = useCallback((updatedBatch) => {
    if (!pollerRef.current) return;
    if (autoStartRef.current && isBatchActive(updatedBatch)) {
      pollerRef.current.start(updatedBatch);
    } else {
      pollerRef.current.stop();
    }
  }, []);

  const pollStatus = pollState.key === pollKey ? pollState : EMPTY_POLL_STATUS;

  return {
    isPolling: active && Boolean(autoStart) && !pollStatus.pausedOnError,
    isFetching: pollStatus.fetching,
    pollError: pollStatus.error,
    pausedOnError: pollStatus.pausedOnError,
    consecutiveErrors: pollStatus.consecutiveErrors,
    refreshNow,
    resumeIfActive,
  };
}
