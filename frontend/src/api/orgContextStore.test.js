import assert from "node:assert/strict";
import test from "node:test";

import {
  clearVerifiedOrganizationId,
  getVerifiedOrganizationId,
  isGlobalApiPath,
  isOrganizationSuspendedError,
  resolveOrganizationHeader,
  resolveSuspendedOrganizationId,
  setVerifiedOrganizationId,
} from "./orgContextStore.js";

test("global endpoints never receive X-Organization-ID even when an org is verified", () => {
  const globalPaths = [
    "/",
    "/auth/login",
    "/auth/register",
    "/auth/refresh",
    "/auth/logout",
    "/auth/me",
    "/api/auth/me",
    "/organization-requests",
    "/organization-requests/",
    "/organization-requests/mine",
    "/organization-requests/12/cancel",
    "/organization-requests/admin",
    "/organization-requests/12/approve",
    "/organizations",
    "/organizations/",
    "/organizations/quota",
    "/organizations/quota/",
    "/organizations/invitations/accept",
    "/organizations/invitations/preview?token=abc",
    "/organizations/42/suspend",
    "/organizations/42/reactivate",
    "/organizations/42/status",
    "/organizations/42/recover-ownership",
    "/organizations/42/admin",
    "/organizations/42/admin/invitations/inv-1",
  ];

  for (const path of globalPaths) {
    assert.equal(isGlobalApiPath(path), true, `Expected global path: ${path}`);
    assert.equal(
      resolveOrganizationHeader(path, {}, "42"),
      null,
      `Expected no X-Organization-ID header for ${path}`,
    );
  }
});

test("org-scoped endpoints receive X-Organization-ID only when verified and matching path", () => {
  assert.equal(resolveOrganizationHeader("/jobs/", {}, null), null);
  assert.equal(resolveOrganizationHeader("/jobs/", { skipOrgHeader: true }, "7"), null);
  assert.equal(resolveOrganizationHeader("/jobs/", {}, "7"), "7");
  assert.equal(resolveOrganizationHeader("/jobs/quota", {}, "7"), "7");
  assert.equal(resolveOrganizationHeader("/jobs/15/resumes/batch", {}, "7"), "7");
  assert.equal(resolveOrganizationHeader("/jobs/15/scoring-runs/latest", {}, "7"), "7");
  assert.equal(resolveOrganizationHeader("/organizations/7/members", {}, "7"), "7");
  assert.equal(resolveOrganizationHeader("/organizations/7/invitations", {}, "7"), "7");
  assert.equal(resolveOrganizationHeader("/organizations/7", {}, "7"), "7");

  // Never attach a mismatched X-Organization-ID header on path-scoped org routes
  assert.equal(resolveOrganizationHeader("/organizations/9/members", {}, "7"), null);
  assert.equal(resolveOrganizationHeader("/organizations/9", {}, "7"), null);
});

test("verified organization store only accepts positive integer IDs", () => {
  clearVerifiedOrganizationId();
  assert.equal(getVerifiedOrganizationId(), null);

  setVerifiedOrganizationId("18");
  assert.equal(getVerifiedOrganizationId(), "18");

  setVerifiedOrganizationId("0");
  assert.equal(getVerifiedOrganizationId(), null);

  setVerifiedOrganizationId("not-a-number");
  assert.equal(getVerifiedOrganizationId(), null);

  setVerifiedOrganizationId(25);
  assert.equal(getVerifiedOrganizationId(), "25");

  clearVerifiedOrganizationId();
  assert.equal(getVerifiedOrganizationId(), null);
});

test("isOrganizationSuspendedError identifies 409 suspension responses only", () => {
  assert.equal(
    isOrganizationSuspendedError({
      response: { status: 409, data: { detail: "Organization is suspended" } },
    }),
    true,
  );
  assert.equal(
    isOrganizationSuspendedError({
      response: { status: 409, data: { detail: "Batch item already completed" } },
    }),
    false,
  );
  assert.equal(
    isOrganizationSuspendedError({
      response: { status: 403, data: { detail: "Organization is suspended" } },
    }),
    false,
  );
});

test("resolveSuspendedOrganizationId ignores global 409 suspension errors like invitation accept", () => {
  assert.equal(
    resolveSuspendedOrganizationId(
      {
        config: { url: "/organizations/invitations/accept", skipOrgHeader: true },
        response: { status: 409, data: { detail: "Organization is suspended" } },
      },
      "7",
    ),
    null,
  );
  assert.equal(
    resolveSuspendedOrganizationId(
      {
        config: { url: "/jobs/" },
        response: { status: 409, data: { detail: "Organization is suspended" } },
      },
      "7",
    ),
    "7",
  );
  assert.equal(
    resolveSuspendedOrganizationId({
      config: { url: "/organizations/9/members" },
      response: { status: 409, data: { detail: "Organization is suspended" } },
    }),
    "9",
  );
});
