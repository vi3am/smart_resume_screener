import assert from "node:assert/strict";
import test from "node:test";

import { createRefreshCoordinator, isAuthLifecyclePath } from "./refreshCoordinator.js";
import {
  clearAccessToken,
  getAccessToken,
  isTokenValid,
  setAccessToken,
} from "./tokenStore.js";

function buildJwt(expSeconds) {
  const header = Buffer.from(JSON.stringify({ alg: "HS256", typ: "JWT" })).toString("base64url");
  const payload = Buffer.from(JSON.stringify({ sub: "user@example.com", exp: expSeconds })).toString("base64url");
  return `${header}.${payload}.signature`;
}

test("single-flight refresh deduplicates concurrent refresh calls to prevent token-family reuse", async () => {
  let networkCalls = 0;
  let successCalls = 0;
  let resolveNetwork;

  const coordinator = createRefreshCoordinator({
    requestRefresh: () => {
      networkCalls += 1;
      return new Promise((resolve) => {
        resolveNetwork = resolve;
      });
    },
    onSuccess: () => {
      successCalls += 1;
    },
  });

  const p1 = coordinator.refresh();
  const p2 = coordinator.refresh();
  const p3 = coordinator.refresh();
  const p4 = coordinator.refresh();
  const p5 = coordinator.refresh();

  assert.equal(coordinator.isRefreshing(), true);
  assert.equal(networkCalls, 1);

  resolveNetwork("fresh-access-token-1");
  const results = await Promise.all([p1, p2, p3, p4, p5]);

  assert.deepEqual(results, [
    "fresh-access-token-1",
    "fresh-access-token-1",
    "fresh-access-token-1",
    "fresh-access-token-1",
    "fresh-access-token-1",
  ]);
  assert.equal(networkCalls, 1);
  assert.equal(successCalls, 1);
  assert.equal(coordinator.isRefreshing(), false);

  // Subsequent refresh after settlement issues a new call cleanly.
  const nextCall = coordinator.refresh();
  assert.equal(networkCalls, 2);
  resolveNetwork("fresh-access-token-2");
  assert.equal(await nextCall, "fresh-access-token-2");
});

test("single-flight refresh failure notifies onFailure once and rejects all concurrent callers", async () => {
  let failureCalls = 0;
  let rejectNetwork;

  const coordinator = createRefreshCoordinator({
    requestRefresh: () =>
      new Promise((_, reject) => {
        rejectNetwork = reject;
      }),
    onFailure: () => {
      failureCalls += 1;
    },
  });

  const p1 = coordinator.refresh();
  const p2 = coordinator.refresh();

  rejectNetwork(new Error("Refresh token expired"));

  const settled = await Promise.allSettled([p1, p2]);
  assert.equal(settled[0].status, "rejected");
  assert.equal(settled[1].status, "rejected");
  assert.equal(failureCalls, 1);
  assert.equal(coordinator.isRefreshing(), false);
});

test("isAuthLifecyclePath blocks 401 refresh loops on auth endpoints but allows /auth/me and /auth/security", () => {
  assert.equal(isAuthLifecyclePath("/auth/config"), true);
  assert.equal(isAuthLifecyclePath("/auth/login"), true);
  assert.equal(isAuthLifecyclePath("/auth/login/verify-otp"), true);
  assert.equal(isAuthLifecyclePath("/auth/login/resend-otp"), true);
  assert.equal(isAuthLifecyclePath("/auth/register"), true);
  assert.equal(isAuthLifecyclePath("/auth/register/start"), true);
  assert.equal(isAuthLifecyclePath("/auth/register/verify"), true);
  assert.equal(isAuthLifecyclePath("/auth/register/resend"), true);
  assert.equal(isAuthLifecyclePath("/auth/password/forgot"), true);
  assert.equal(isAuthLifecyclePath("/auth/password/verify-otp"), true);
  assert.equal(isAuthLifecyclePath("/auth/password/reset"), true);
  assert.equal(isAuthLifecyclePath("/auth/google"), true);
  assert.equal(isAuthLifecyclePath("/auth/otp/request"), true);
  assert.equal(isAuthLifecyclePath("/auth/otp/verify"), true);
  assert.equal(isAuthLifecyclePath("/auth/refresh"), true);
  assert.equal(isAuthLifecyclePath("/auth/logout"), true);
  assert.equal(isAuthLifecyclePath("/api/auth/refresh?retry=1"), true);
  assert.equal(isAuthLifecyclePath("/auth/me"), false);
  assert.equal(isAuthLifecyclePath("/auth/security"), false);
  assert.equal(isAuthLifecyclePath("/auth/2fa/enable/request"), false);
  assert.equal(isAuthLifecyclePath("/jobs/"), false);
});

test("in-memory tokenStore validates JWT expiry without using browser storage", () => {
  const futureToken = buildJwt(Math.floor(Date.now() / 1000) + 300);
  const expiredToken = buildJwt(Math.floor(Date.now() / 1000) - 60);

  clearAccessToken();
  assert.equal(getAccessToken(), null);

  setAccessToken(futureToken);
  assert.equal(getAccessToken(), futureToken);
  assert.equal(isTokenValid(futureToken), true);
  assert.equal(isTokenValid(expiredToken), false);
  assert.equal(isTokenValid("malformed"), false);

  clearAccessToken();
  assert.equal(getAccessToken(), null);
});
