import assert from "node:assert/strict";
import test from "node:test";
import {
  clearVerifiedOrganizationId,
  getVerifiedOrganizationId,
  setVerifiedOrganizationId,
} from "./orgContextStore.js";
import { createRefreshCoordinator, isAuthLifecyclePath } from "./refreshCoordinator.js";
import {
  clearAccessToken,
  getAccessToken,
  isTokenValid,
  setAccessToken,
} from "./tokenStore.js";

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

test("access tokens stay strictly in memory and never touch localStorage or sessionStorage", () => {
  const writes = [];
  const originalLocalDescriptor = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  const originalSessionDescriptor = Object.getOwnPropertyDescriptor(globalThis, "sessionStorage");

  const spyStorage = {
    setItem: (k, v) => writes.push({ k, v }),
    getItem: () => null,
    removeItem: () => {},
  };

  Object.defineProperty(globalThis, "localStorage", { value: spyStorage, configurable: true });
  Object.defineProperty(globalThis, "sessionStorage", { value: spyStorage, configurable: true });

  try {
    const token = makeJwt(300);
    setAccessToken(token);
    assert.equal(getAccessToken(), token);
    assert.equal(isTokenValid(token), true);
    assert.equal(writes.length, 0);

    clearAccessToken();
    assert.equal(getAccessToken(), null);
    assert.equal(writes.length, 0);
  } finally {
    if (originalLocalDescriptor) {
      Object.defineProperty(globalThis, "localStorage", originalLocalDescriptor);
    } else {
      delete globalThis.localStorage;
    }
    if (originalSessionDescriptor) {
      Object.defineProperty(globalThis, "sessionStorage", originalSessionDescriptor);
    } else {
      delete globalThis.sessionStorage;
    }
  }
});

test("refresh failure clears in-memory access token and verified organization context", async () => {
  setAccessToken(makeJwt(300));
  setVerifiedOrganizationId("12");

  const coordinator = createRefreshCoordinator({
    requestRefresh: async () => {
      throw new Error("401 Unauthorized");
    },
    onFailure: () => {
      clearAccessToken();
      clearVerifiedOrganizationId();
    },
  });

  await assert.rejects(() => coordinator.refresh(), /401 Unauthorized/);
  assert.equal(getAccessToken(), null);
  assert.equal(getVerifiedOrganizationId(), null);
  assert.equal(coordinator.isRefreshing(), false);
});

test("auth lifecycle endpoints never trigger recursive 401 refresh loops", () => {
  for (const path of ["/auth/login", "/auth/register", "/auth/refresh", "/auth/logout", "/api/auth/refresh"]) {
    assert.equal(isAuthLifecyclePath(path), true, `Expected lifecycle path: ${path}`);
  }
  assert.equal(isAuthLifecyclePath("/auth/me"), false);
  assert.equal(isAuthLifecyclePath("/organization-requests/mine"), false);
  assert.equal(isAuthLifecyclePath("/organizations/invitations/preview"), false);
  assert.equal(isAuthLifecyclePath("/organizations/invitations/accept"), false);
});
