import axios from "axios";
import {
  clearVerifiedOrganizationId,
  getVerifiedOrganizationId,
  resolveOrganizationHeader,
  resolveSuspendedOrganizationId,
} from "./orgContextStore.js";
import {
  createRefreshCoordinator,
  isAuthLifecyclePath,
} from "./refreshCoordinator.js";
import {
  clearAccessToken,
  getAccessToken,
  isTokenValid,
  setAccessToken,
} from "./tokenStore.js";

export const API_BASE_URL = "/api";

const authFailureListeners = new Set();
const tokenRefreshedListeners = new Set();
const orgSuspendedListeners = new Set();

export function subscribeAuthSessionExpired(listener) {
  authFailureListeners.add(listener);
  return () => authFailureListeners.delete(listener);
}

export function subscribeTokenRefreshed(listener) {
  tokenRefreshedListeners.add(listener);
  return () => tokenRefreshedListeners.delete(listener);
}

export function subscribeOrganizationSuspended(listener) {
  orgSuspendedListeners.add(listener);
  return () => orgSuspendedListeners.delete(listener);
}

function notifyAuthFailure(reason) {
  for (const listener of authFailureListeners) {
    listener(reason);
  }
}

function notifyTokenRefreshed(accessToken) {
  for (const listener of tokenRefreshedListeners) {
    listener(accessToken);
  }
}

function notifyOrganizationSuspended(payload) {
  for (const listener of orgSuspendedListeners) {
    listener(payload);
  }
}

/**
 * Dedicated bare Axios client for POST /api/auth/refresh so it bypasses
 * request/response interceptors and can never recurse on 401.
 */
const refreshClient = axios.create({
  baseURL: API_BASE_URL,
  withCredentials: true,
});

const refreshCoordinator = createRefreshCoordinator({
  requestRefresh: async () => {
    const { data } = await refreshClient.post("/auth/refresh", {});
    return data?.access_token;
  },
  onSuccess: (accessToken) => {
    setAccessToken(accessToken);
    notifyTokenRefreshed(accessToken);
  },
  onFailure: () => {
    clearAccessToken();
    clearVerifiedOrganizationId();
  },
});

export function refreshAccessToken() {
  return refreshCoordinator.refresh();
}

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  withCredentials: true,
});

function setHeader(headers, name, value) {
  if (typeof headers?.set === "function") {
    headers.set(name, value);
  } else {
    headers[name] = value;
  }
}

function deleteHeader(headers, name) {
  if (typeof headers?.delete === "function") {
    headers.delete(name);
  } else if (headers && name in headers) {
    delete headers[name];
  }
}

function getHeader(headers, name) {
  if (typeof headers?.get === "function") {
    return headers.get(name);
  }
  return headers?.[name] ?? headers?.[name.toLowerCase()];
}

apiClient.interceptors.request.use((config) => {
  const headers = config.headers ?? {};

  const token = getAccessToken();
  if (token && isTokenValid(token)) {
    setHeader(headers, "Authorization", `Bearer ${token}`);
  } else if (!config._explicitAuthorization) {
    deleteHeader(headers, "Authorization");
  }

  const orgHeader = resolveOrganizationHeader(
    config.url,
    config,
    getVerifiedOrganizationId(),
  );
  if (orgHeader) {
    setHeader(headers, "X-Organization-ID", orgHeader);
  } else if (!config._explicitOrgHeader) {
    deleteHeader(headers, "X-Organization-ID");
  }

  config.headers = headers;
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const config = error?.config;
    const status = error?.response?.status;

    const suspendedOrgId = resolveSuspendedOrganizationId(
      error,
      getHeader(config?.headers, "X-Organization-ID"),
    );
    if (suspendedOrgId) {
      notifyOrganizationSuspended({
        organizationId: suspendedOrgId,
        detail: error?.response?.data?.detail || "Organization is suspended",
      });
      return Promise.reject(error);
    }

    if (
      status !== 401
      || !config
      || config._authRetry
      || config.skipAuthRefresh
      || isAuthLifecyclePath(config.url)
    ) {
      return Promise.reject(error);
    }

    config._authRetry = true;

    try {
      const nextToken = await refreshAccessToken();
      config.headers = config.headers ?? {};
      setHeader(config.headers, "Authorization", `Bearer ${nextToken}`);
      return apiClient(config);
    } catch (refreshError) {
      clearAccessToken();
      clearVerifiedOrganizationId();
      notifyAuthFailure(refreshError);
      return Promise.reject(error);
    }
  },
);

export default apiClient;
