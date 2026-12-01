import { useCallback, useEffect, useRef, useState } from "react";
import { listJobBatches } from "../api/batchesApi.js";
import { extractApiError } from "../api/errorMessage.js";
import { listResumes } from "../api/resumesApi.js";
import { createBatchPoller } from "../utils/batchPolling.js";
import {
  LIVE_POLL_INTERVAL_MS,
  LIVE_POLL_MAX_BACKOFF_MS,
  LIVE_POLL_MAX_CONSECUTIVE_ERRORS,
  hasInFlightJobWork,
} from "../utils/resumeLiveSync.js";

const EMPTY_SYNC_STATE = {
  error: "",
  pausedOnError: false,
  consecutiveErrors: 0,
};

/**
 * Automatically polls job resumes and batches while any item is queued or processing,
 * keeping table rows, batch progress, and notifications updated in real time without page refresh.
 */
export function useJobResumesLiveSync({
  enabled,
  jobId,
  activeOrganizationId,
  hasInFlight,
  onSyncData,
}) {
  const scopeKey = `${Boolean(enabled)}:${activeOrganizationId ?? "none"}:${jobId ?? "none"}`;

  const [syncState, setSyncState] = useState({
    key: scopeKey,
    ...EMPTY_SYNC_STATE,
  });

  const pollerRef = useRef(null);
  const onSyncDataRef = useRef(onSyncData);
  const syncEpochRef = useRef(0);

  const invalidateInFlight = useCallback(() => {
    syncEpochRef.current += 1;
  }, []);

  useEffect(() => {
    onSyncDataRef.current = onSyncData;
  }, [onSyncData]);

  useEffect(() => {
    if (!enabled || !activeOrganizationId || !jobId) {
      pollerRef.current?.stop();
      pollerRef.current = null;
      return undefined;
    }

    const poller = createBatchPoller({
      fetchBatch: async () => {
        const requestEpoch = syncEpochRef.current;
        const [resumes, batches] = await Promise.all([
          listResumes(jobId),
          listJobBatches(jobId, { limit: 10 }),
        ]);
        return { resumes, batches, _epoch: requestEpoch };
      },
      isActive: hasInFlightJobWork,
      isDocumentHidden: () =>
        typeof document !== "undefined" && document.visibilityState === "hidden",
      baseIntervalMs: LIVE_POLL_INTERVAL_MS,
      maxBackoffMs: LIVE_POLL_MAX_BACKOFF_MS,
      maxConsecutiveErrors: LIVE_POLL_MAX_CONSECUTIVE_ERRORS,
      onData: (snapshot) => {
        if (snapshot?._epoch !== syncEpochRef.current) {
          return;
        }
        setSyncState({
          key: scopeKey,
          ...EMPTY_SYNC_STATE,
        });
        onSyncDataRef.current?.({
          resumes: snapshot.resumes,
          batches: snapshot.batches,
        });
      },
      onError: (error, info) => {
        const parsed = extractApiError(
          error,
          "Unable to refresh resume processing status right now.",
        );
        setSyncState({
          key: scopeKey,
          error: parsed.message,
          pausedOnError: info.pausedOnError,
          consecutiveErrors: info.consecutiveErrors,
        });
      },
    });

    pollerRef.current = poller;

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
  }, [enabled, activeOrganizationId, jobId, scopeKey]);

  useEffect(() => {
    const poller = pollerRef.current;
    if (!enabled || !activeOrganizationId || !jobId || !poller) {
      return;
    }
    if (hasInFlight) {
      if (!poller.isRunning()) {
        poller.start({ resumes: [{ status: "queued" }], batches: [] });
      }
    } else if (poller.isRunning()) {
      poller.stop();
    }
  }, [hasInFlight, enabled, activeOrganizationId, jobId]);

  const syncNow = useCallback(async () => {
    if (!pollerRef.current) return null;
    setSyncState({
      key: scopeKey,
      ...EMPTY_SYNC_STATE,
    });
    return pollerRef.current.refreshNow();
  }, [scopeKey]);

  const status = syncState.key === scopeKey ? syncState : EMPTY_SYNC_STATE;

  return {
    isLiveSyncing: Boolean(
      enabled && activeOrganizationId && jobId && hasInFlight && !status.pausedOnError,
    ),
    syncError: status.error,
    pausedOnError: status.pausedOnError,
    syncNow,
    invalidateInFlight,
  };
}
