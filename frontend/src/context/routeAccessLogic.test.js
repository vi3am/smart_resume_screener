import assert from "node:assert/strict";
import test from "node:test";
import {
  resolveOrgRequiredRouteAccess,
  resolvePlatformAdminRouteAccess,
  resolveProtectedRouteAccess,
  resolveRootRedirectTarget,
} from "./routeAccessLogic.js";

test("route access logic handles all 8 authentication and organization scenarios", () => {
  // 1. Unauthenticated user
  assert.deepEqual(
    resolveProtectedRouteAccess({ isBootstrapping: false, isAuthenticated: false }),
    { action: "redirect", to: "/login" },
  );
  assert.equal(
    resolveRootRedirectTarget({
      isAuthenticated: false,
      isPlatformAdmin: false,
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
      isPlatformAdmin: false,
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
      isPlatformAdmin: false,
      activeOrganization: { id: 2, name: "Beta", role: "admin" },
      hasOrganizations: true,
    }),
    "/workspace",
  );

  // 5. Platform Admin (with zero orgs) -> allowed on /admin and root redirects to /admin
  assert.deepEqual(
    resolvePlatformAdminRouteAccess({
      isBootstrapping: false,
      user: { is_platform_admin: true },
      activeOrganization: null,
      hasOrganizations: false,
    }),
    { action: "allow" },
  );
  assert.equal(
    resolveRootRedirectTarget({
      isAuthenticated: true,
      isPlatformAdmin: true,
      activeOrganization: null,
      hasOrganizations: false,
    }),
    "/admin",
  );

  // 6. Non-Platform Admin -> denied on /admin with safe fallback home
  assert.deepEqual(
    resolvePlatformAdminRouteAccess({
      isBootstrapping: false,
      user: { is_platform_admin: false },
      activeOrganization: { id: 2, name: "Beta", role: "owner" },
      hasOrganizations: true,
    }),
    { action: "deny", safeHome: "/workspace" },
  );
  assert.deepEqual(
    resolvePlatformAdminRouteAccess({
      isBootstrapping: false,
      user: { is_platform_admin: false },
      activeOrganization: null,
      hasOrganizations: true,
    }),
    { action: "deny", safeHome: "/select-organization" },
  );
  assert.deepEqual(
    resolvePlatformAdminRouteAccess({
      isBootstrapping: false,
      user: { is_platform_admin: false },
      activeOrganization: null,
      hasOrganizations: false,
    }),
    { action: "deny", safeHome: "/onboarding" },
  );
});
