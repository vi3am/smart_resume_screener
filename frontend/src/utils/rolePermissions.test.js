import assert from "node:assert/strict";
import test from "node:test";
import {
  canDeleteJobs,
  canWriteJobs,
  isReadOnlyOrg,
} from "./rolePermissions.js";

test("owner and admin in active organization can write and delete jobs", () => {
  for (const role of ["owner", "admin", "OWNER", " Admin "]) {
    const ctx = {
      activeOrganization: { id: 1, name: "Acme", role },
      activeRole: role,
      isActiveOrgSuspended: false,
    };
    assert.equal(canWriteJobs(ctx), true, `Expected write access for ${role}`);
    assert.equal(canDeleteJobs(ctx), true, `Expected delete access for ${role}`);
    assert.equal(isReadOnlyOrg(ctx), false, `Expected non-read-only for ${role}`);
  }
});

test("recruiter in active organization can write jobs but cannot delete jobs", () => {
  const ctx = {
    activeOrganization: { id: 1, name: "Acme", role: "recruiter" },
    activeRole: "recruiter",
    isActiveOrgSuspended: false,
  };
  assert.equal(canWriteJobs(ctx), true);
  assert.equal(canDeleteJobs(ctx), false);
  assert.equal(isReadOnlyOrg(ctx), false);
});

test("viewer is strictly read-only and cannot write or delete jobs", () => {
  const ctx = {
    activeOrganization: { id: 1, name: "Acme", role: "viewer" },
    activeRole: "viewer",
    isActiveOrgSuspended: false,
  };
  assert.equal(canWriteJobs(ctx), false);
  assert.equal(canDeleteJobs(ctx), false);
  assert.equal(isReadOnlyOrg(ctx), true);
});

test("suspended organization blocks write and delete permissions for all roles including owner", () => {
  for (const role of ["owner", "admin", "recruiter", "viewer"]) {
    const ctx = {
      activeOrganization: { id: 2, name: "Suspended Co", role },
      activeRole: role,
      isActiveOrgSuspended: true,
    };
    assert.equal(canWriteJobs(ctx), false, `Suspended org must block write for ${role}`);
    assert.equal(canDeleteJobs(ctx), false, `Suspended org must block delete for ${role}`);
    assert.equal(isReadOnlyOrg(ctx), true, `Suspended org must be read-only for ${role}`);
  }
});

test("missing organization or unknown role defaults safely to read-only", () => {
  assert.equal(canWriteJobs(undefined), false);
  assert.equal(canDeleteJobs(undefined), false);
  assert.equal(isReadOnlyOrg(undefined), true);

  assert.equal(
    canWriteJobs({ activeOrganization: null, activeRole: "owner", isActiveOrgSuspended: false }),
    false,
  );
  assert.equal(
    canDeleteJobs({ activeOrganization: null, activeRole: "owner", isActiveOrgSuspended: false }),
    false,
  );
  assert.equal(
    isReadOnlyOrg({ activeOrganization: null, activeRole: "owner", isActiveOrgSuspended: false }),
    true,
  );

  assert.equal(
    canWriteJobs({ activeOrganization: { id: 1 }, activeRole: "unknown_role", isActiveOrgSuspended: false }),
    false,
  );
});

test("falls back to activeOrganization.role when activeRole is omitted", () => {
  const ctx = {
    activeOrganization: { id: 3, name: "Beta", role: "admin" },
    isActiveOrgSuspended: false,
  };
  assert.equal(canWriteJobs(ctx), true);
  assert.equal(canDeleteJobs(ctx), true);
  assert.equal(isReadOnlyOrg(ctx), false);
});
