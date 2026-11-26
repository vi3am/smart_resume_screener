import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import apiClient, {
  refreshAccessToken,
  subscribeAuthSessionExpired,
  subscribeTokenRefreshed,
} from "../api/client.js";
import { clearVerifiedOrganizationId } from "../api/orgContextStore.js";
import { clearSavedOrganizationId } from "./organizationUtils.js";
import {
  clearAccessToken,
  getTokenExpiration,
  isTokenValid,
  setAccessToken,
} from "../api/tokenStore.js";
import { AuthContext } from "./authContext.js";

const INACTIVE_ACCOUNT_MESSAGE =
  "Your account is inactive. Contact an administrator to restore access.";
const SESSION_EXPIRED_MESSAGE =
  "Your session has expired. Please sign in again.";
const LOGOUT_PARTIAL_FAILURE_MESSAGE =
  "Signed out on this device, but we could not confirm sign-out with the server. Close your browser if you are using a shared device.";

async function fetchAuthoritativeUser() {
  const { data } = await apiClient.get("/auth/me", { skipOrgHeader: true });
  return data;
}

function mapChallengeResponse(data) {
  return {
    requiresOtp: true,
    challengeToken: data.challenge_token,
    expiresIn: data.expires_in,
    cooldownSeconds: data.cooldown_seconds,
    maskedEmail: data.masked_email,
  };
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [status, setStatus] = useState("loading");
  const [authNotice, setAuthNotice] = useState("");
  const [tokenExpiration, setTokenExpiration] = useState(null);
  const [sessionRevision, setSessionRevision] = useState(0);
  const mountedRef = useRef(true);

  const clearSessionState = useCallback((notice = "") => {
    clearAccessToken();
    clearVerifiedOrganizationId();
    setTokenExpiration(null);
    setUser(null);
    setStatus("unauthenticated");
    setSessionRevision((prev) => prev + 1);
    setAuthNotice(notice || "");
  }, []);

  const rejectInactiveUser = useCallback(async () => {
    try {
      await apiClient.post("/auth/logout", {}, { skipOrgHeader: true, skipAuthRefresh: true });
    } catch {
      // Best-effort cookie revocation.
    }
    if (mountedRef.current) {
      clearSessionState(INACTIVE_ACCOUNT_MESSAGE);
    }
  }, [clearSessionState]);

  const hydrateFromAccessToken = useCallback(
    async (accessToken) => {
      if (!isTokenValid(accessToken)) {
        throw new Error("Received an invalid or expired access token");
      }

      setAccessToken(accessToken);
      const expiration = getTokenExpiration(accessToken);
      const profile = await fetchAuthoritativeUser();

      if (profile?.is_active !== true) {
        await rejectInactiveUser();
        const inactiveError = new Error(INACTIVE_ACCOUNT_MESSAGE);
        inactiveError.code = "ACCOUNT_INACTIVE";
        throw inactiveError;
      }

      if (mountedRef.current) {
        setTokenExpiration(expiration);
        setUser(profile);
        setAuthNotice("");
        setStatus("authenticated");
      }

      return profile;
    },
    [rejectInactiveUser],
  );

  // Bootstrap session on page load via single-flight POST /api/auth/refresh + GET /api/auth/me.
  // Because refreshAccessToken() is single-flighted, React StrictMode double-mounts share one
  // refresh call and never trigger refresh-token rotation reuse.
  useEffect(() => {
    mountedRef.current = true;
    let cancelled = false;

    async function bootstrap() {
      try {
        const accessToken = await refreshAccessToken();
        if (cancelled) return;
        await hydrateFromAccessToken(accessToken);
      } catch (error) {
        if (cancelled) return;
        if (error?.code !== "ACCOUNT_INACTIVE") {
          clearSessionState("");
        }
      }
    }

    void bootstrap();

    return () => {
      cancelled = true;
      mountedRef.current = false;
    };
  }, [clearSessionState, hydrateFromAccessToken]);

  // Keep auth state synchronized with Axios interceptor refresh/expiry events.
  useEffect(() => {
    const unsubscribeExpired = subscribeAuthSessionExpired(() => {
      clearSessionState(SESSION_EXPIRED_MESSAGE);
    });
    const unsubscribeRefreshed = subscribeTokenRefreshed((nextToken) => {
      setTokenExpiration(getTokenExpiration(nextToken));
    });

    return () => {
      unsubscribeExpired();
      unsubscribeRefreshed();
    };
  }, [clearSessionState]);

  // Proactively refresh access token 60 seconds prior to JWT expiration.
  useEffect(() => {
    if (status !== "authenticated" || tokenExpiration === null) {
      return undefined;
    }

    const delayMs = Math.max(tokenExpiration - Date.now() - 60_000, 0);
    const timerId = window.setTimeout(() => {
      refreshAccessToken().catch(() => {
        clearSessionState(SESSION_EXPIRED_MESSAGE);
      });
    }, delayMs);

    return () => window.clearTimeout(timerId);
  }, [status, tokenExpiration, clearSessionState]);

  const login = useCallback(
    async ({ email, password }) => {
      setAuthNotice("");
      const { data } = await apiClient.post(
        "/auth/login",
        { email, password },
        { skipOrgHeader: true, skipAuthRefresh: true },
      );
      if (data?.requires_otp) {
        return mapChallengeResponse(data);
      }
      const profile = await hydrateFromAccessToken(data.access_token);
      return { requiresOtp: false, profile };
    },
    [hydrateFromAccessToken],
  );

  const verifyLoginOtp = useCallback(
    async ({ challenge_token, code }) => {
      setAuthNotice("");
      const { data } = await apiClient.post(
        "/auth/login/verify-otp",
        { challenge_token, code },
        { skipOrgHeader: true, skipAuthRefresh: true },
      );
      return hydrateFromAccessToken(data.access_token);
    },
    [hydrateFromAccessToken],
  );

  const resendLoginOtp = useCallback(async (challenge_token) => {
    const { data } = await apiClient.post(
      "/auth/login/resend-otp",
      { challenge_token },
      { skipOrgHeader: true, skipAuthRefresh: true },
    );
    return mapChallengeResponse(data);
  }, []);

  const register = useCallback(
    async ({ email, password, full_name }) => {
      setAuthNotice("");
      const payload = { email, password };
      if (typeof full_name === "string" && full_name.trim()) {
        payload.full_name = full_name.trim();
      }
      const { data } = await apiClient.post("/auth/register", payload, {
        skipOrgHeader: true,
        skipAuthRefresh: true,
      });
      return hydrateFromAccessToken(data.access_token);
    },
    [hydrateFromAccessToken],
  );

  const startPasswordRegister = useCallback(async ({ email, password, full_name }) => {
    setAuthNotice("");
    const payload = { email, password };
    if (typeof full_name === "string" && full_name.trim()) {
      payload.full_name = full_name.trim();
    }
    const { data } = await apiClient.post("/auth/register/start", payload, {
      skipOrgHeader: true,
      skipAuthRefresh: true,
    });
    return mapChallengeResponse(data);
  }, []);

  const verifyPasswordRegister = useCallback(
    async ({ challenge_token, code }) => {
      setAuthNotice("");
      const { data } = await apiClient.post(
        "/auth/register/verify",
        { challenge_token, code },
        { skipOrgHeader: true, skipAuthRefresh: true },
      );
      return hydrateFromAccessToken(data.access_token);
    },
    [hydrateFromAccessToken],
  );

  const resendRegisterOtp = useCallback(async (challenge_token) => {
    const { data } = await apiClient.post(
      "/auth/register/resend",
      { challenge_token },
      { skipOrgHeader: true, skipAuthRefresh: true },
    );
    return mapChallengeResponse(data);
  }, []);

  const requestEmailOtp = useCallback(async ({ email, purpose }) => {
    setAuthNotice("");
    const { data } = await apiClient.post(
      "/auth/otp/request",
      { email, purpose },
      { skipOrgHeader: true, skipAuthRefresh: true },
    );
    return data;
  }, []);

  const verifyEmailOtp = useCallback(
    async ({ email, code, purpose, full_name }) => {
      setAuthNotice("");
      const payload = { email, code, purpose };
      if (typeof full_name === "string" && full_name.trim()) {
        payload.full_name = full_name.trim();
      }
      const { data } = await apiClient.post("/auth/otp/verify", payload, {
        skipOrgHeader: true,
        skipAuthRefresh: true,
      });
      return hydrateFromAccessToken(data.access_token);
    },
    [hydrateFromAccessToken],
  );

  const loginWithGoogle = useCallback(
    async ({ code, id_token, redirect_uri = "postmessage" }) => {
      setAuthNotice("");
      const payload = { redirect_uri };
      if (code) payload.code = code;
      if (id_token) payload.id_token = id_token;
      const { data } = await apiClient.post("/auth/google", payload, {
        skipOrgHeader: true,
        skipAuthRefresh: true,
      });
      if (data?.requires_otp) {
        return mapChallengeResponse(data);
      }
      const profile = await hydrateFromAccessToken(data.access_token);
      return { requiresOtp: false, profile };
    },
    [hydrateFromAccessToken],
  );

  const logout = useCallback(async () => {
    let serverRevoked = false;
    try {
      await apiClient.post("/auth/logout", {}, { skipOrgHeader: true, skipAuthRefresh: true });
      serverRevoked = true;
    } catch {
      serverRevoked = false;
    } finally {
      clearSavedOrganizationId();
      clearSessionState(serverRevoked ? "" : LOGOUT_PARTIAL_FAILURE_MESSAGE);
    }
    return { serverRevoked };
  }, [clearSessionState]);

  const refreshUser = useCallback(async () => {
    const profile = await fetchAuthoritativeUser();
    if (profile?.is_active !== true) {
      await rejectInactiveUser();
      return null;
    }
    if (mountedRef.current) {
      setUser(profile);
      setStatus("authenticated");
    }
    return profile;
  }, [rejectInactiveUser]);

  const clearAuthNotice = useCallback(() => {
    setAuthNotice("");
  }, []);

  const value = useMemo(
    () => ({
      user,
      status,
      authNotice,
      sessionRevision,
      isBootstrapping: status === "loading",
      isAuthenticated: status === "authenticated" && user?.is_active === true,
      isPlatformAdmin: user?.is_platform_admin === true,
      login,
      verifyLoginOtp,
      resendLoginOtp,
      register,
      startPasswordRegister,
      verifyPasswordRegister,
      resendRegisterOtp,
      requestEmailOtp,
      verifyEmailOtp,
      loginWithGoogle,
      logout,
      refreshUser,
      clearAuthNotice,
    }),
    [
      user,
      status,
      authNotice,
      sessionRevision,
      login,
      verifyLoginOtp,
      resendLoginOtp,
      register,
      startPasswordRegister,
      verifyPasswordRegister,
      resendRegisterOtp,
      requestEmailOtp,
      verifyEmailOtp,
      loginWithGoogle,
      logout,
      refreshUser,
      clearAuthNotice,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
