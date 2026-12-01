import assert from "node:assert/strict";
import test from "node:test";
import {
  buildInvitationAcceptLink,
  canChangeMemberRole,
  canDeleteOrganization,
  canLeaveOrganization,
  canManageMembers,
  canRemoveMember,
  canRevokeInvitation,
  canTransferOwnership,
  canUpdateOrganization,
  canViewInvitations,
  formatOrganizationDate,
  getAssignableRolesForMember,
  getEligibleOwnershipTransferTargets,
  getInvitableRoles,
  getRoleBadgeVariant,
  getRoleDescription,
  resolvePostLeaveDestination,
  sortOrganizationMembers,
  validateInviteForm,
  validateOrganizationName,
} from "./organizationDomain.js";

function makeCtx(role, extra = {}) {
  return {
    activeOrganization: { id: 1, name: "Acme Recruiting", role },
    activeRole: role,
    isActiveOrgSuspended: false,
    ...extra,
  };
}

const SAMPLE_MEMBERS = [
  { id: 1, user_id: 101, email: "owner@acme.test", full_name: "Alice Owner", role: "owner", is_self: false },
  { id: 2, user_id: 102, email: "admin@acme.test", full_name: "Bob Admin", role: "admin", is_self: false },
  { id: 3, user_id: 103, email: "recruiter@acme.test", full_name: "Carol Recruiter", role: "recruiter", is_self: false },
  { id: 4, user_id: 104, email: "viewer@acme.test", full_name: "Dan Viewer", role: "viewer", is_self: false },
  { id: 5, user_id: 105, email: "self@acme.test", full_name: "Self Member", role: "admin", is_self: true },
];

test("owner permissions grant full org management, invite, role change, removal, transfer, and block direct leave", () => {
  const ctx = makeCtx("owner");
  assert.equal(canViewInvitations(ctx), true);
  assert.equal(canManageMembers(ctx), true);
  assert.deepEqual(getInvitableRoles(ctx), ["admin", "recruiter", "viewer"]);
  assert.equal(canTransferOwnership(ctx), true);
  assert.equal(canLeaveOrganization(ctx), false);

  assert.equal(canRevokeInvitation(ctx, { id: "1", role: "admin" }), true);
  assert.equal(canRevokeInvitation(ctx, { id: "2", role: "recruiter" }), true);
  assert.equal(canRevokeInvitation(ctx, { id: "3", role: "viewer" }), true);

  assert.deepEqual(getAssignableRolesForMember(ctx, SAMPLE_MEMBERS[0]), []);
  assert.deepEqual(getAssignableRolesForMember(ctx, SAMPLE_MEMBERS[1]), ["admin", "recruiter", "viewer"]);
  assert.deepEqual(getAssignableRolesForMember(ctx, SAMPLE_MEMBERS[2]), ["admin", "recruiter", "viewer"]);
  assert.deepEqual(getAssignableRolesForMember(ctx, { ...SAMPLE_MEMBERS[0], is_self: true }), []);

  assert.equal(canRemoveMember(ctx, SAMPLE_MEMBERS[0]), false);
  assert.equal(canRemoveMember(ctx, SAMPLE_MEMBERS[1]), true);
  assert.equal(canRemoveMember(ctx, SAMPLE_MEMBERS[2]), true);
  assert.equal(canRemoveMember(ctx, { ...SAMPLE_MEMBERS[1], is_self: true }), false);
});

test("admin permissions enforce backend restrictions on admin invites, role changes, removals, ownership transfer, and leave", () => {
  const ctx = makeCtx("admin");
  assert.equal(canViewInvitations(ctx), true);
  assert.equal(canManageMembers(ctx), true);
  assert.deepEqual(getInvitableRoles(ctx), ["recruiter", "viewer"]);
  assert.equal(canTransferOwnership(ctx), false);
  assert.equal(canLeaveOrganization(ctx), true);

  assert.equal(canRevokeInvitation(ctx, { id: "1", role: "admin" }), false);
  assert.equal(canRevokeInvitation(ctx, { id: "2", role: "recruiter" }), true);
  assert.equal(canRevokeInvitation(ctx, { id: "3", role: "viewer" }), true);

  // Admin cannot change owner, another admin, or self; can change recruiter/viewer
  assert.deepEqual(getAssignableRolesForMember(ctx, SAMPLE_MEMBERS[0]), []);
  assert.deepEqual(getAssignableRolesForMember(ctx, SAMPLE_MEMBERS[1]), []);
  assert.deepEqual(getAssignableRolesForMember(ctx, SAMPLE_MEMBERS[4]), []);
  assert.deepEqual(getAssignableRolesForMember(ctx, SAMPLE_MEMBERS[2]), ["recruiter", "viewer"]);
  assert.deepEqual(getAssignableRolesForMember(ctx, SAMPLE_MEMBERS[3]), ["recruiter", "viewer"]);

  assert.equal(canChangeMemberRole(ctx, SAMPLE_MEMBERS[1]), false);
  assert.equal(canChangeMemberRole(ctx, SAMPLE_MEMBERS[2]), true);

  assert.equal(canRemoveMember(ctx, SAMPLE_MEMBERS[0]), false);
  assert.equal(canRemoveMember(ctx, SAMPLE_MEMBERS[1]), false);
  assert.equal(canRemoveMember(ctx, SAMPLE_MEMBERS[4]), false);
  assert.equal(canRemoveMember(ctx, SAMPLE_MEMBERS[2]), true);
  assert.equal(canRemoveMember(ctx, SAMPLE_MEMBERS[3]), true);
});

test("recruiter and viewer cannot view invitations, invite, modify roles, remove members, or transfer ownership, but can leave", () => {
  for (const role of ["recruiter", "viewer"]) {
    const ctx = makeCtx(role);
    assert.equal(canViewInvitations(ctx), false);
    assert.equal(canManageMembers(ctx), false);
    assert.deepEqual(getInvitableRoles(ctx), []);
    assert.equal(canTransferOwnership(ctx), false);
    assert.equal(canLeaveOrganization(ctx), true);
    assert.equal(canRevokeInvitation(ctx, { id: "1", role: "viewer" }), false);
    for (const member of SAMPLE_MEMBERS) {
      assert.equal(canChangeMemberRole(ctx, member), false);
      assert.equal(canRemoveMember(ctx, member), false);
    }
  }
});

test("platform admin flag never elevates organization-level privileges", () => {
  const viewerPlatformAdmin = makeCtx("viewer", { isPlatformAdmin: true });
  assert.equal(canViewInvitations(viewerPlatformAdmin), false);
  assert.equal(canManageMembers(viewerPlatformAdmin), false);
  assert.deepEqual(getInvitableRoles(viewerPlatformAdmin), []);
  assert.equal(canTransferOwnership(viewerPlatformAdmin), false);
  assert.equal(canChangeMemberRole(viewerPlatformAdmin, SAMPLE_MEMBERS[2]), false);
  assert.equal(canRemoveMember(viewerPlatformAdmin, SAMPLE_MEMBERS[2]), false);

  const adminPlatformAdmin = makeCtx("admin", { isPlatformAdmin: true });
  assert.equal(canTransferOwnership(adminPlatformAdmin), false);
  assert.equal(canRemoveMember(adminPlatformAdmin, SAMPLE_MEMBERS[1]), false);
});

test("suspended organizations, missing context, and unknown roles fail closed", () => {
  for (const role of ["owner", "admin", "recruiter", "viewer"]) {
    const suspended = makeCtx(role, { isActiveOrgSuspended: true });
    assert.equal(canViewInvitations(suspended), false);
    assert.equal(canManageMembers(suspended), false);
    assert.deepEqual(getInvitableRoles(suspended), []);
    assert.equal(canTransferOwnership(suspended), false);
    assert.equal(canLeaveOrganization(suspended), false);
    assert.equal(canChangeMemberRole(suspended, SAMPLE_MEMBERS[2]), false);
    assert.equal(canRemoveMember(suspended, SAMPLE_MEMBERS[2]), false);
    assert.equal(canRevokeInvitation(suspended, { id: "1", role: "viewer" }), false);
  }

  for (const badCtx of [undefined, null, { activeOrganization: null, activeRole: "owner" }, makeCtx("superadmin")]) {
    assert.equal(canManageMembers(badCtx), false);
    assert.equal(canTransferOwnership(badCtx), false);
    assert.equal(canLeaveOrganization(badCtx), false);
  }
});

test("getEligibleOwnershipTransferTargets returns non-self non-owner members only for active owner", () => {
  const selfOwner = { ...SAMPLE_MEMBERS[0], is_self: true };
  const list = [selfOwner, SAMPLE_MEMBERS[1], SAMPLE_MEMBERS[2], { id: 9, user_id: null, role: "viewer", is_self: false }];

  const targets = getEligibleOwnershipTransferTargets(list, makeCtx("owner"));
  assert.deepEqual(
    targets.map((m) => m.user_id),
    [102, 103],
  );

  assert.deepEqual(getEligibleOwnershipTransferTargets(list, makeCtx("admin")), []);
  assert.deepEqual(
    getEligibleOwnershipTransferTargets(list, makeCtx("owner", { isActiveOrgSuspended: true })),
    [],
  );
});

test("validateInviteForm validates email and role strictly against actor eligibility", () => {
  const adminCtx = makeCtx("admin");
  const ownerCtx = makeCtx("owner");

  const invalidEmail = validateInviteForm({ email: "bad-email", role: "recruiter" }, ownerCtx);
  assert.equal(invalidEmail.valid, false);
  assert.ok(invalidEmail.errors.email);

  const adminTryingAdminRole = validateInviteForm({ email: "x@acme.test", role: "admin" }, adminCtx);
  assert.equal(adminTryingAdminRole.valid, false);
  assert.ok(adminTryingAdminRole.errors.role);

  const ok = validateInviteForm({ email: " NewHire@Acme.Test ", role: "admin" }, ownerCtx);
  assert.equal(ok.valid, true);
  assert.deepEqual(ok.payload, { email: "newhire@acme.test", role: "admin" });
});

test("buildInvitationAcceptLink constructs verified /invitations/:token URL safely", () => {
  assert.equal(
    buildInvitationAcceptLink("tok+abc/123", "http://127.0.0.1:5173/"),
    "http://127.0.0.1:5173/invitations/tok%2Babc%2F123",
  );
  assert.equal(buildInvitationAcceptLink("", "http://127.0.0.1:5173"), "");
  assert.equal(buildInvitationAcceptLink("abc", ""), "");
  assert.equal(buildInvitationAcceptLink("abc", "javascript:alert(1)"), "");
});

test("sorting, formatting, role metadata, and post-leave destination behave deterministically", () => {
  const sorted = sortOrganizationMembers([
    SAMPLE_MEMBERS[3],
    SAMPLE_MEMBERS[1],
    SAMPLE_MEMBERS[0],
    SAMPLE_MEMBERS[2],
  ]);
  assert.deepEqual(
    sorted.map((m) => m.role),
    ["owner", "admin", "recruiter", "viewer"],
  );

  assert.equal(formatOrganizationDate(null), "Not specified");
  assert.notEqual(formatOrganizationDate("2026-11-21T12:00:00Z"), "Not specified");
  assert.equal(getRoleBadgeVariant("owner"), "brand");
  assert.equal(getRoleBadgeVariant("unknown"), "neutral");
  assert.ok(getRoleDescription("owner").length > 10);

  assert.equal(resolvePostLeaveDestination([{ id: 2, name: "Other" }]), "/select-organization");
  assert.equal(resolvePostLeaveDestination([]), "/onboarding");
});

test("organization update and delete permissions require active owner and validate names", () => {
  assert.equal(canUpdateOrganization(makeCtx("owner")), true);
  assert.equal(canDeleteOrganization(makeCtx("owner")), true);

  for (const role of ["admin", "recruiter", "viewer"]) {
    assert.equal(canUpdateOrganization(makeCtx(role)), false);
    assert.equal(canDeleteOrganization(makeCtx(role)), false);
  }

  assert.equal(canUpdateOrganization(makeCtx("owner", { isActiveOrgSuspended: true })), false);
  assert.equal(canDeleteOrganization(makeCtx("owner", { isActiveOrgSuspended: true })), false);
  assert.equal(canUpdateOrganization(makeCtx("viewer", { isPlatformAdmin: true })), false);

  assert.deepEqual(validateOrganizationName("  New Name  ", "Old Name"), {
    valid: true,
    value: "New Name",
    error: "",
  });
  assert.equal(validateOrganizationName("   ", "Old Name").valid, false);
  assert.equal(validateOrganizationName("A".repeat(161), "Old Name").valid, false);
  assert.equal(validateOrganizationName("  Old Name ", "Old Name").valid, false);
});
