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

export async function updateUserProfile({ full_name }, { client = apiClient } = {}) {
  const { data } = await client.patch(
    "/auth/me",
    { full_name: full_name ?? null },
    { skipOrgHeader: true },
  );
  return data;
}

export async function changePassword(
  { current_password, new_password },
  {
    client = apiClient,
    ensureFreshToken = ensureValidAccessToken,
    refresh = client === apiClient ? refreshAccessToken : null,
  } = {},
) {
  await ensureFreshToken();
  const { data } = await client.post(
    "/auth/password/change",
    { current_password, new_password },
    { skipOrgHeader: true, skipAuthRefresh: true },
  );
  if (typeof refresh === "function") {
    await refresh().catch(() => {});
  }
  return data;
}

export async function requestPasswordReset({ email }, { client = apiClient } = {}) {
  const { data } = await client.post(
    "/auth/password/forgot",
    { email },
    { skipOrgHeader: true, skipAuthRefresh: true },
  );
  return data;
}

export async function verifyPasswordResetOtp({ email, code }, { client = apiClient } = {}) {
  const { data } = await client.post(
    "/auth/password/verify-otp",
    { email, code },
    { skipOrgHeader: true, skipAuthRefresh: true },
  );
  return data;
}

export async function confirmPasswordReset(
  { email, code, reset_token, new_password },
  { client = apiClient } = {},
) {
  const payload = reset_token
    ? { reset_token, new_password }
    : { email, code, new_password };
  const { data } = await client.post(
    "/auth/password/reset",
    payload,
    { skipOrgHeader: true, skipAuthRefresh: true },
  );
  return data;
}

export async function requestDeleteAccountOtp({ client = apiClient } = {}) {
  const { data } = await client.post(
    "/auth/account/delete/request",
    {},
    { skipOrgHeader: true },
  );
  return data;
}

export async function deleteAccount(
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
  const { data } = await client.delete("/auth/me", {
    data: payload,
    skipOrgHeader: true,
    skipAuthRefresh: true,
  });
  return data;
}
