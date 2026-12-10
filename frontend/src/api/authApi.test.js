import assert from "node:assert/strict";
import test from "node:test";
import {
  changePassword,
  confirmPasswordReset,
  deleteAccount,
  disableTwoFactor,
  requestDeleteAccountOtp,
  requestDisableTwoFactor,
  requestPasswordReset,
  updateUserProfile,
  verifyEnableTwoFactor,
  verifyPasswordResetOtp,
} from "./authApi.js";
import apiClient from "./client.js";
import { clearAccessToken, setAccessToken } from "./tokenStore.js";

function makeJwt(expSecondsFromNow) {
  const header = Buffer.from(JSON.stringify({ alg: "HS256", typ: "JWT" })).toString("base64url");
  const payload = Buffer.from(
    JSON.stringify({
      sub: "recruiter@example.com",
      typ: "access",
      exp: Math.floor(Date.now() / 1000) + expSecondsFromNow,
    }),
  ).toString("base64url");
  return `${header}.${payload}.signature`;
}

test("verifyEnableTwoFactor and disableTwoFactor pass skipAuthRefresh: true and skipOrgHeader: true", async () => {
  const calls = [];
  let ensureCalls = 0;
  const mockClient = {
    async post(url, body, config) {
      calls.push({ url, body, config });
      return { data: { two_factor_enabled: url.includes("enable") } };
    },
  };
  const ensureFreshToken = async () => {
    ensureCalls += 1;
  };

  await verifyEnableTwoFactor(
    { challenge_token: "ct-1", code: "123456" },
    { client: mockClient, ensureFreshToken },
  );
  await disableTwoFactor(
    { password: "MyPassword123!" },
    { client: mockClient, ensureFreshToken },
  );
  await disableTwoFactor(
    { challenge_token: "ct-disable", code: "654321" },
    { client: mockClient, ensureFreshToken },
  );

  assert.equal(ensureCalls, 3);
  assert.deepEqual(calls, [
    {
      url: "/auth/2fa/enable/verify",
      body: { challenge_token: "ct-1", code: "123456" },
      config: { skipOrgHeader: true, skipAuthRefresh: true },
    },
    {
      url: "/auth/2fa/disable",
      body: { password: "MyPassword123!" },
      config: { skipOrgHeader: true, skipAuthRefresh: true },
    },
    {
      url: "/auth/2fa/disable",
      body: { challenge_token: "ct-disable", code: "654321" },
      config: { skipOrgHeader: true, skipAuthRefresh: true },
    },
  ]);
});

test("requestDisableTwoFactor posts to /auth/2fa/disable/request with skipOrgHeader: true", async () => {
  const calls = [];
  const mockClient = {
    async post(url, body, config) {
      calls.push({ url, body, config });
      return { data: { requires_otp: true, challenge_token: "ct-dis" } };
    },
  };

  const res = await requestDisableTwoFactor({ client: mockClient });
  assert.equal(res.challenge_token, "ct-dis");
  assert.deepEqual(calls, [
    {
      url: "/auth/2fa/disable/request",
      body: {},
      config: { skipOrgHeader: true },
    },
  ]);
});

test("401 on verifyEnableTwoFactor or disableTwoFactor through apiClient does not retry or trigger refresh", async () => {
  const originalAdapter = apiClient.defaults.adapter;
  const requests = [];
  setAccessToken(makeJwt(300));

  apiClient.defaults.adapter = async (config) => {
    requests.push({ url: config.url, skipAuthRefresh: config.skipAuthRefresh });
    throw {
      config,
      response: {
        status: 401,
        data: { detail: "Invalid or expired verification code" },
      },
    };
  };

  try {
    await assert.rejects(
      () => verifyEnableTwoFactor({ challenge_token: "ct-bad", code: "000000" }),
      (err) => err?.response?.status === 401,
    );
    await assert.rejects(
      () => disableTwoFactor({ password: "wrong-password" }),
      (err) => err?.response?.status === 401,
    );
    assert.equal(requests.length, 2);
    assert.equal(requests[0].url, "/auth/2fa/enable/verify");
    assert.equal(requests[0].skipAuthRefresh, true);
    assert.equal(requests[1].url, "/auth/2fa/disable");
    assert.equal(requests[1].skipAuthRefresh, true);
  } finally {
    apiClient.defaults.adapter = originalAdapter;
    clearAccessToken();
  }
});

test("profile update, password reset/change, and deleteAccount configure skipOrgHeader and skipAuthRefresh safely", async () => {
  const calls = [];
  const mockClient = {
    async patch(url, body, config) {
      calls.push({ method: "PATCH", url, body, config });
      return { data: { id: 1, full_name: body.full_name } };
    },
    async post(url, body, config) {
      calls.push({ method: "POST", url, body, config });
      return { data: { ok: true } };
    },
    async delete(url, config) {
      calls.push({ method: "DELETE", url, config });
      return { data: { deleted: true } };
    },
  };
  let ensureCount = 0;
  const ensureFreshToken = async () => {
    ensureCount += 1;
  };

  await updateUserProfile({ full_name: "Alice" }, { client: mockClient });
  let refreshCount = 0;
  await changePassword(
    { current_password: "OldPassword1!", new_password: "NewPassword1!" },
    {
      client: mockClient,
      ensureFreshToken,
      refresh: async () => {
        refreshCount += 1;
      },
    },
  );
  assert.equal(refreshCount, 1);
  await requestPasswordReset({ email: "user@example.com" }, { client: mockClient });
  await verifyPasswordResetOtp({ email: "user@example.com", code: "123456" }, { client: mockClient });
  await confirmPasswordReset(
    { reset_token: "rt-123", new_password: "NewPassword1!" },
    { client: mockClient },
  );
  await confirmPasswordReset(
    { email: "user@example.com", code: "123456", new_password: "NewPassword1!" },
    { client: mockClient },
  );
  await requestDeleteAccountOtp({ client: mockClient });
  await deleteAccount(
    { password: "MyPassword123!" },
    { client: mockClient, ensureFreshToken },
  );

  assert.equal(ensureCount, 2);
  assert.deepEqual(calls, [
    {
      method: "PATCH",
      url: "/auth/me",
      body: { full_name: "Alice" },
      config: { skipOrgHeader: true },
    },
    {
      method: "POST",
      url: "/auth/password/change",
      body: { current_password: "OldPassword1!", new_password: "NewPassword1!" },
      config: { skipOrgHeader: true, skipAuthRefresh: true },
    },
    {
      method: "POST",
      url: "/auth/password/forgot",
      body: { email: "user@example.com" },
      config: { skipOrgHeader: true, skipAuthRefresh: true },
    },
    {
      method: "POST",
      url: "/auth/password/verify-otp",
      body: { email: "user@example.com", code: "123456" },
      config: { skipOrgHeader: true, skipAuthRefresh: true },
    },
    {
      method: "POST",
      url: "/auth/password/reset",
      body: { reset_token: "rt-123", new_password: "NewPassword1!" },
      config: { skipOrgHeader: true, skipAuthRefresh: true },
    },
    {
      method: "POST",
      url: "/auth/password/reset",
      body: { email: "user@example.com", code: "123456", new_password: "NewPassword1!" },
      config: { skipOrgHeader: true, skipAuthRefresh: true },
    },
    {
      method: "POST",
      url: "/auth/account/delete/request",
      body: {},
      config: { skipOrgHeader: true },
    },
    {
      method: "DELETE",
      url: "/auth/me",
      config: {
        data: { password: "MyPassword123!" },
        skipOrgHeader: true,
        skipAuthRefresh: true,
      },
    },
  ]);
});
