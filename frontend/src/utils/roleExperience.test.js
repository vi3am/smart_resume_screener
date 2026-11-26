import assert from "node:assert/strict";
import test from "node:test";
import {
  ROLE_EXPERIENCE_PROFILES,
  getRoleProfile,
  normalizeRoleKey,
  resolveAppMode,
  resolveDefaultJobTab,
  resolveRoleExperience,
  summarizeMembersByRole,
} from "./roleExperience.js";

test("normalizeRoleKey normalizes supported organization and platform roles only", () => {
  assert.equal(normalizeRoleKey(" OWNER "), "owner");
  assert.equal(normalizeRoleKey("Admin"), "admin");
  assert.equal(normalizeRoleKey("recruiter"), "recruiter");
  assert.equal(normalizeRoleKey("viewer"), "viewer");
  assert.equal(normalizeRoleKey("platform_admin"), "platform_admin");
  assert.equal(normalizeRoleKey("onboarding"), "onboarding");
  assert.equal(normalizeRoleKey("superuser"), null);
  assert.equal(normalizeRoleKey(null), null);
});

test("resolveAppMode separates platform_admin, workspace, and onboarding strictly", () => {
  assert.equal(
    resolveAppMode({
      pathname: "/admin/requests",
      isPlatformAdmin: true,
      activeOrganization: { id: 1, role: "viewer" },
      hasOrganizations: true,
    }),
    "platform_admin",
  );

  assert.equal(
    resolveAppMode({
      pathname: "/workspace",
      isPlatformAdmin: true,
      activeOrganization: { id: 1, role: "viewer" },
      hasOrganizations: true,
    }),
    "workspace",
  );

  assert.equal(
    resolveAppMode({
      pathname: "/admin",
      isPlatformAdmin: true,
      activeOrganization: null,
      hasOrganizations: false,
    }),
    "platform_admin",
  );

  assert.equal(
    resolveAppMode({
      pathname: "/onboarding",
      isPlatformAdmin: false,
      activeOrganization: null,
      hasOrganizations: false,
    }),
    "onboarding",
  );

  assert.equal(
    resolveAppMode({
      pathname: "/onboarding",
      isPlatformAdmin: true,
      activeOrganization: null,
      hasOrganizations: false,
    }),
    "onboarding",
  );
});

test("resolveRoleExperience never escalates org permissions from isPlatformAdmin", () => {
  const viewerAdmin = resolveRoleExperience({
    activeRole: "viewer",
    isPlatformAdmin: true,
    hasOrganizations: true,
    activeOrganization: { id: 12, name: "Beta Org", role: "viewer" },
    isActiveOrgSuspended: false,
    pathname: "/workspace",
  });

  assert.equal(viewerAdmin.mode, "workspace");
  assert.equal(viewerAdmin.roleKey, "viewer");
  assert.equal(viewerAdmin.isReadOnly, true);
  assert.equal(viewerAdmin.showScoringEngineCard, false);
  assert.equal(viewerAdmin.showControlPlaneSwitch, true);
  assert.equal(viewerAdmin.profile.nav.sectionLabel, "Review");
  assert.equal(viewerAdmin.profile.nav.dashboardLabel, "Dashboard");
  assert.equal(viewerAdmin.profile.nav.teamLabel, "Directory");
});

test("resolveRoleExperience returns distinct profiles for all 6 states and suspended orgs", () => {
  const ownerExp = resolveRoleExperience({
    activeRole: "owner",
    hasOrganizations: true,
    activeOrganization: { id: 1, role: "owner" },
    pathname: "/workspace",
  });
  assert.equal(ownerExp.roleKey, "owner");
  assert.equal(ownerExp.isReadOnly, false);
  assert.equal(ownerExp.profile.nav.sectionLabel, "Owner");
  assert.equal(ownerExp.profile.nav.teamLabel, "Team");

  const suspendedOwnerExp = resolveRoleExperience({
    activeRole: "owner",
    hasOrganizations: true,
    activeOrganization: { id: 1, role: "owner" },
    isActiveOrgSuspended: true,
    pathname: "/workspace",
  });
  assert.equal(suspendedOwnerExp.isReadOnly, true);

  const adminExp = resolveRoleExperience({
    activeRole: "admin",
    hasOrganizations: true,
    activeOrganization: { id: 1, role: "admin" },
    pathname: "/workspace",
  });
  assert.equal(adminExp.roleKey, "admin");
  assert.equal(adminExp.profile.nav.sectionLabel, "Admin");
  assert.equal(adminExp.profile.nav.dashboardLabel, "Dashboard");

  const recruiterExp = resolveRoleExperience({
    activeRole: "recruiter",
    hasOrganizations: true,
    activeOrganization: { id: 1, role: "recruiter" },
    pathname: "/jobs",
  });
  assert.equal(recruiterExp.roleKey, "recruiter");
  assert.equal(recruiterExp.profile.nav.sectionLabel, "Hiring");
  assert.equal(recruiterExp.profile.nav.teamLabel, "Directory");

  const platformExp = resolveRoleExperience({
    isPlatformAdmin: true,
    hasOrganizations: false,
    activeOrganization: null,
    pathname: "/admin",
  });
  assert.equal(platformExp.mode, "platform_admin");
  assert.equal(platformExp.roleKey, "platform_admin");
  assert.equal(platformExp.showScoringEngineCard, false);
  assert.equal(platformExp.showWorkspaceSwitcher, false);

  const zeroOrgExp = resolveRoleExperience({
    isPlatformAdmin: false,
    hasOrganizations: false,
    activeOrganization: null,
    pathname: "/onboarding",
  });
  assert.equal(zeroOrgExp.mode, "onboarding");
  assert.equal(zeroOrgExp.roleKey, "onboarding");
  assert.equal(zeroOrgExp.showScoringEngineCard, false);
  assert.equal(zeroOrgExp.showWorkspaceSwitcher, false);
});

test("resolveDefaultJobTab lands viewers directly on screening and others on overview", () => {
  assert.equal(resolveDefaultJobTab("viewer"), "screening");
  assert.equal(resolveDefaultJobTab(" VIEWER "), "screening");
  assert.equal(resolveDefaultJobTab("recruiter"), "overview");
  assert.equal(resolveDefaultJobTab("admin"), "overview");
  assert.equal(resolveDefaultJobTab("owner"), "overview");
  assert.equal(resolveDefaultJobTab(null), "overview");
});

test("summarizeMembersByRole counts role breakdown safely", () => {
  assert.deepEqual(summarizeMembersByRole(null), {
    total: 0,
    owner: 0,
    admin: 0,
    recruiter: 0,
    viewer: 0,
  });

  assert.deepEqual(
    summarizeMembersByRole([
      { id: 1, role: "owner" },
      { id: 2, role: "admin" },
      { id: 3, role: "recruiter" },
      { id: 4, role: "recruiter" },
      { id: 5, role: "viewer" },
      { id: 6, role: "unknown" },
    ]),
    {
      total: 6,
      owner: 1,
      admin: 1,
      recruiter: 2,
      viewer: 1,
    },
  );
});

test("all 6 role experience profiles define capability lists", () => {
  for (const key of ["owner", "admin", "recruiter", "viewer", "platform_admin", "onboarding"]) {
    const profile = getRoleProfile(key);
    assert.equal(profile, ROLE_EXPERIENCE_PROFILES[key]);
    assert.ok(profile.capabilities.allowed.length > 0);
    assert.ok(profile.capabilities.restricted.length > 0);
  }
});
