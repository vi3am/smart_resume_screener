/**
 * Controlled, bounded adaptive polling controller for active resume batches.
 *
 * Guarantees:
 * - Polls only while the batch is active (queued/processing).
 * - Stops automatically on terminal state, stop()/unmount, or repeated errors.
 * - Prevents overlapping requests (schedules next poll only after current finishes).
 * - Pauses while the browser tab is hidden and checks once when visible again.
 * - Applies bounded exponential backoff on transient failures.
 */

export const BASE_POLL_INTERVAL_MS = 4000;
export const MAX_POLL_BACKOFF_MS = 30000;
export const MAX_CONSECUTIVE_POLL_ERRORS = 5;

export function computeNextPollDelay(
  consecutiveErrors = 0,
  baseIntervalMs = BASE_POLL_INTERVAL_MS,
  maxBackoffMs = MAX_POLL_BACKOFF_MS,
) {
  const safeErrors = Math.max(0, Math.floor(Number(consecutiveErrors) || 0));
  const delay = baseIntervalMs * (2 ** safeErrors);
  return Math.min(maxBackoffMs, Math.max(baseIntervalMs, delay));
}

export function createBatchPoller({
  fetchBatch,
  isActive,
  isDocumentHidden = () => false,
  onData,
  onError,
  onStateChange,
  scheduleTimer = (fn, ms) => globalThis.setTimeout(fn, ms),
  cancelTimer = (id) => globalThis.clearTimeout(id),
  baseIntervalMs = BASE_POLL_INTERVAL_MS,
  maxBackoffMs = MAX_POLL_BACKOFF_MS,
  maxConsecutiveErrors = MAX_CONSECUTIVE_POLL_ERRORS,
}) {
  let running = false;
  let inFlightPromise = null;
  let timerId = null;
  let consecutiveErrors = 0;
  let pausedOnError = false;
  let stopped = false;

  function emitState() {
    onStateChange?.({
      isPolling: running && !pausedOnError,
      isFetching: Boolean(inFlightPromise),
      consecutiveErrors,
      pausedOnError,
    });
  }

  function clearScheduled() {
    if (timerId !== null) {
      cancelTimer(timerId);
      timerId = null;
    }
  }

  function scheduleNext() {
    clearScheduled();
    if (!running || stopped || pausedOnError || isDocumentHidden()) {
      emitState();
      return;
    }

    const delay = computeNextPollDelay(consecutiveErrors, baseIntervalMs, maxBackoffMs);
    timerId = scheduleTimer(() => {
      timerId = null;
      void executePoll();
    }, delay);
    emitState();
  }

  async function executePoll({ isManual = false, resumeLoop = true } = {}) {
    if (stopped) return null;
    if (inFlightPromise) return inFlightPromise;

    clearScheduled();
    if (isManual) {
      pausedOnError = false;
    }

    const runPromise = (async () => {
      try {
        const data = await fetchBatch();
        if (stopped) return null;

        consecutiveErrors = 0;
        pausedOnError = false;
        onData?.(data);

        if (isActive(data) && (resumeLoop || running)) {
          running = true;
          scheduleNext();
        } else {
          running = false;
          clearScheduled();
          emitState();
        }
        return data;
      } catch (error) {
        if (stopped) return null;

        consecutiveErrors += 1;
        if (consecutiveErrors >= maxConsecutiveErrors) {
          pausedOnError = true;
          running = false;
          clearScheduled();
        }

        onError?.(error, {
          consecutiveErrors,
          pausedOnError,
        });

        if (!pausedOnError && running) {
          scheduleNext();
        } else {
          emitState();
        }
        return null;
      } finally {
        inFlightPromise = null;
        emitState();
      }
    })();

    inFlightPromise = runPromise;
    emitState();
    return runPromise;
  }

  return {
    start(initialBatch) {
      stopped = false;
      pausedOnError = false;
      consecutiveErrors = 0;

      if (!isActive(initialBatch)) {
        running = false;
        clearScheduled();
        emitState();
        return;
      }

      running = true;
      scheduleNext();
    },

    stop() {
      stopped = true;
      running = false;
      clearScheduled();
      emitState();
    },

    refreshNow({ resumeLoop = true } = {}) {
      stopped = false;
      return executePoll({ isManual: true, resumeLoop });
    },

    handleVisibilityChange() {
      if (stopped || !running || pausedOnError) return Promise.resolve(null);
      if (isDocumentHidden()) {
        clearScheduled();
        emitState();
        return Promise.resolve(null);
      }
      return executePoll({ isManual: false });
    },

    isRunning() {
      return running && !stopped && !pausedOnError;
    },
  };
}
