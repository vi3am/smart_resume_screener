const staleKey = (jobId) => `scoring-stale:${jobId}`;

export function markScoringStale(jobId) {
  try {
    localStorage.setItem(staleKey(jobId), "true");
  } catch {
    // Ignore storage failures in private browsing or restricted environments.
  }
}

export function isScoringStale(jobId) {
  try {
    return localStorage.getItem(staleKey(jobId)) === "true";
  } catch {
    return false;
  }
}

export function clearScoringStale(jobId) {
  try {
    localStorage.removeItem(staleKey(jobId));
  } catch {
    // Ignore storage failures.
  }
}
