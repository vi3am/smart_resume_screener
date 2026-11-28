import assert from "node:assert/strict";
import test from "node:test";
import {
  resolveOrgRequiredRouteAccess,
  resolveProtectedRouteAccess,
  resolveRootRedirectTarget,
} from "./routeAccessLogic.js";

test("route access logic handles authentication and organization scenarios", () => {
  // 1. Unauthenticated user
  assert.deepEqual(
    resolveProtectedRouteAccess({ isBootstrapping: false, isAuthenticated: false }),
    { action: "redirect", to: "/login" },
  );
  assert.equal(
    resolveRootRedirectTarget({
      isAuthenticated: false,
      activeOrganization: null,
      hasOrganizations: false,
    }),
    "/login",
  );

  // 2. Authenticated user with zero organizations
  assert.deepEqual(
    resolveOrgRequiredRouteAccess({
      isBootstrapping: false,
      hasOrganizations: false,
      activeOrganization: null,
    }),
    { action: "redirect", to: "/onboarding" },
  );
  assert.equal(
    resolveRootRedirectTarget({
      isAuthenticated: true,
      activeOrganization: null,
      hasOrganizations: false,
    }),
    "/onboarding",
  );

  // 3. Authenticated user with one organization (not yet selected -> explicit selection)
  assert.deepEqual(
    resolveOrgRequiredRouteAccess({
      isBootstrapping: false,
      hasOrganizations: true,
      activeOrganization: null,
    }),
    { action: "redirect", to: "/select-organization" },
  );

  // 4. Authenticated user with multiple organizations & valid active selection
  assert.deepEqual(
    resolveOrgRequiredRouteAccess({
      isBootstrapping: false,
      hasOrganizations: true,
      activeOrganization: { id: 2, name: "Beta", role: "admin" },
    }),
    { action: "allow" },
  );
  assert.equal(
    resolveRootRedirectTarget({
      isAuthenticated: true,
      activeOrganization: { id: 2, name: "Beta", role: "admin" },
      hasOrganizations: true,
    }),
    "/workspace",
  );
});
