import apiClient from "./client.js";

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

export async function verifyEnableTwoFactor({ challenge_token, code }) {
  const { data } = await apiClient.post(
    "/auth/2fa/enable/verify",
    { challenge_token, code },
    { skipOrgHeader: true },
  );
  return data;
}

export async function disableTwoFactor({ password } = {}) {
  const payload = typeof password === "string" && password ? { password } : {};
  const { data } = await apiClient.post("/auth/2fa/disable", payload, {
    skipOrgHeader: true,
  });
  return data;
}
