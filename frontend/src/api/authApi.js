import apiClient, { refreshAccessToken } from "./client.js";
import { getAccessToken, isTokenValid } from "./tokenStore.js";

async function ensureValidAccessToken({
  getToken = getAccessToken,
  validateToken = isTokenValid,
  refresh = refreshAccessToken,
} = {}) {
  const token = getToken();
  if (!token || !validateToken(token)) {
    await refresh();
  }
}

export async function fetchAuthConfig() {
  const { data } = await apiClient.get("/auth/config", {
    skipOrgHeader: true,
    skipAuthRefresh: true,
  });
  return data;
}

export async function fetchAuthSecurity() {
  const { data } = await apiClient.get("/auth/security", {
    skipOrgHeader: true,
  });
  return data;
}

export async function requestEnableTwoFactor() {
  const { data } = await apiClient.post(
    "/auth/2fa/enable/request",
    {},
    { skipOrgHeader: true },
  );
  return data;
}

export async function verifyEnableTwoFactor(
  { challenge_token, code },
  { client = apiClient, ensureFreshToken = ensureValidAccessToken } = {},
) {
  await ensureFreshToken();
  const { data } = await client.post(
    "/auth/2fa/enable/verify",
    { challenge_token, code },
    { skipOrgHeader: true, skipAuthRefresh: true },
  );
  return data;
}

export async function requestDisableTwoFactor({ client = apiClient } = {}) {
  const { data } = await client.post(
    "/auth/2fa/disable/request",
    {},
    { skipOrgHeader: true },
  );
  return data;
}

export async function disableTwoFactor(
  { password, challenge_token, code } = {},
  { client = apiClient, ensureFreshToken = ensureValidAccessToken } = {},
) {
  await ensureFreshToken();
  const payload = {};
  if (typeof password === "string" && password) {
    payload.password = password;
  }
  if (typeof challenge_token === "string" && challenge_token) {
    payload.challenge_token = challenge_token;
  }
  if (typeof code === "string" && code) {
    payload.code = code;
  }
  const { data } = await client.post("/auth/2fa/disable", payload, {
    skipOrgHeader: true,
    skipAuthRefresh: true,
  });
  return data;
}
