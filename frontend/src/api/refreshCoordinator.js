import { normalizeApiPath } from "./orgContextStore.js";

/**
 * Auth lifecycle endpoints that must never trigger a 401 refresh-retry loop.
 */
export function isAuthLifecyclePath(rawUrl) {
  const path = normalizeApiPath(rawUrl);
  return /^\/auth\/(config|login(\/(verify-otp|resend-otp))?|register(\/(start|verify|resend))?|password\/(forgot|verify-otp|reset)|refresh|logout|google|otp\/(request|verify))\/?$/.test(
    path,
  );
}

/**
 * Single-flight refresh token coordinator.
 *
 * Ensures concurrent 401 handlers or React StrictMode double-mounts share one
 * POST /api/auth/refresh request, preventing refresh-token rotation reuse
 * (which causes the backend to revoke the entire token family).
 */
export function createRefreshCoordinator({
  requestRefresh,
  onSuccess,
  onFailure,
}) {
  let inFlightPromise = null;

  function refresh() {
    if (inFlightPromise) {
      return inFlightPromise;
    }

    let requestPromise;
    try {
      requestPromise = Promise.resolve(requestRefresh());
    } catch (syncError) {
      requestPromise = Promise.reject(syncError);
    }

    inFlightPromise = requestPromise
      .then((accessToken) => {
        if (typeof accessToken !== "string" || !accessToken.trim()) {
          throw new Error("Refresh response did not include an access token");
        }
        onSuccess?.(accessToken);
        return accessToken;
      })
      .catch((error) => {
        onFailure?.(error);
        throw error;
      })
      .finally(() => {
        inFlightPromise = null;
      });

    return inFlightPromise;
  }

  return {
    refresh,
    isRefreshing: () => inFlightPromise !== null,
  };
}
