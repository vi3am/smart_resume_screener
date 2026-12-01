import assert from "node:assert/strict";
import test from "node:test";
import {
  loadOrganizationManagementData,
  submitCreateInvitation,
  submitDeleteOrganization,
  submitLeaveOrganization,
  submitRemoveMember,
  submitRevokeInvitation,
  submitTransferOwnership,
  submitUpdateMemberRole,
  submitUpdateOrganization,
} from "./organizationWorkflow.js";

function makeCtx(role, extra = {}) {
  return {
    activeOrganization: { id: 7, name: "Acme Co", role },
    activeRole: role,
    isActiveOrgSuspended: false,
    ...extra,
  };
}

test("loadOrganizationManagementData skips invitations endpoint for recruiter and viewer", async () => {
  for (const role of ["recruiter", "viewer"]) {
    let invitesCalled = false;
    const members = [{ id: 1, user_id: 2, email: "u@acme.test", role, is_self: true }];
    const result = await loadOrganizationManagementData({
      organizationId: 7,
      orgContext: makeCtx(role),
      api: {
        listOrganizationMembers: async () => members,
        listOrganizationInvitations: async () => {
          invitesCalled = true;
          return [];
        },
      },
    });
    assert.equal(invitesCalled, false);
    assert.deepEqual(result.members, members);
    assert.equal(result.membersError, "");
    assert.deepEqual(result.invitations, []);
    assert.equal(result.invitationsError, "");
  }
});

test("loadOrganizationManagementData loads both members and invitations for owner and admin and isolates partial failures", async () => {
  const members = [{ id: 1, user_id: 10, email: "o@acme.test", role: "owner", is_self: true }];
  const invitations = [{ id: "inv-1", email: "p@acme.test", role: "viewer" }];

  const fullOk = await loadOrganizationManagementData({
    organizationId: 7,
    orgContext: makeCtx("owner"),
    api: {
      listOrganizationMembers: async () => members,
      listOrganizationInvitations: async () => invitations,
    },
  });
  assert.deepEqual(fullOk, {
    members,
    membersError: "",
    invitations,
    invitationsError: "",
  });

  const partial = await loadOrganizationManagementData({
    organizationId: 7,
    orgContext: makeCtx("admin"),
    api: {
      listOrganizationMembers: async () => members,
      listOrganizationInvitations: async () => {
        throw { response: { status: 500, data: { detail: "Invite store unavailable" } } };
      },
    },
  });
  assert.deepEqual(partial.members, members);
  assert.equal(partial.membersError, "");
  assert.deepEqual(partial.invitations, []);
  assert.equal(partial.invitationsError, "Invite store unavailable");
});

test("submitCreateInvitation validates locally, submits exact payload, refreshes invitations, and keeps token ephemeral", async () => {
  let createCalls = 0;
  const localInvalid = await submitCreateInvitation({
    organizationId: 7,
    orgContext: makeCtx("admin"),
    email: "test@acme.test",
    role: "admin",
    api: {
      createOrganizationInvitation: async () => {
        createCalls += 1;
        return {};
      },
      listOrganizationInvitations: async () => [],
    },
  });
  assert.equal(createCalls, 0);
  assert.equal(localInvalid.ok, false);
  assert.ok(localInvalid.fieldErrors.role);

  const created = {
    id: "inv-new",
    email: "rec@acme.test",
    role: "recruiter",
    token: "ephemeral-secret-token-xyz",
    expires_at: "2026-11-28T00:00:00Z",
  };
  const refreshed = [
    { id: "inv-new", email: "rec@acme.test", role: "recruiter", created_at: "2026-11-21T00:00:00Z", expires_at: "2026-11-28T00:00:00Z" },
  ];
  const ok = await submitCreateInvitation({
    organizationId: 7,
    orgContext: makeCtx("admin"),
    email: "Rec@Acme.test",
    role: "recruiter",
    api: {
      createOrganizationInvitation: async (orgId, payload) => {
        assert.equal(orgId, 7);
        assert.deepEqual(payload, { email: "rec@acme.test", role: "recruiter" });
        return created;
      },
      listOrganizationInvitations: async () => refreshed,
    },
  });
  assert.equal(ok.ok, true);
  assert.deepEqual(ok.createdInvitation, created);
  assert.deepEqual(ok.invitations, refreshed);
});

test("submitRevokeInvitation enforces admin restrictions and refreshes list on success", async () => {
  let revokeCalled = false;
  const blocked = await submitRevokeInvitation({
    organizationId: 7,
    orgContext: makeCtx("admin"),
    invitation: { id: "inv-admin", email: "a@acme.test", role: "admin" },
    api: {
      revokeOrganizationInvitation: async () => {
        revokeCalled = true;
        return {};
      },
      listOrganizationInvitations: async () => [],
    },
  });
  assert.equal(revokeCalled, false);
  assert.equal(blocked.ok, false);

  const ok = await submitRevokeInvitation({
    organizationId: 7,
    orgContext: makeCtx("admin"),
    invitation: { id: "inv-rec", email: "r@acme.test", role: "recruiter" },
    api: {
      revokeOrganizationInvitation: async (orgId, invId) => {
        assert.equal(orgId, 7);
        assert.equal(invId, "inv-rec");
        return { revoked: true };
      },
      listOrganizationInvitations: async () => [],
    },
  });
  assert.equal(ok.ok, true);
  assert.deepEqual(ok.invitations, []);
});

test("submitUpdateMemberRole enforces eligibility, skips no-op role, and refreshes members", async () => {
  let calls = 0;
  const target = { id: 11, user_id: 22, email: "r@acme.test", role: "recruiter", is_self: false };

  const noop = await submitUpdateMemberRole({
    organizationId: 7,
    orgContext: makeCtx("owner"),
    member: target,
    nextRole: "recruiter",
    api: {
      updateOrganizationMemberRole: async () => {
        calls += 1;
        return {};
      },
      listOrganizationMembers: async () => [],
    },
  });
  assert.equal(calls, 0);
  assert.equal(noop.ok, false);

  const updated = [{ ...target, role: "admin" }];
  const ok = await submitUpdateMemberRole({
    organizationId: 7,
    orgContext: makeCtx("owner"),
    member: target,
    nextRole: "admin",
    api: {
      updateOrganizationMemberRole: async (orgId, memberId, role) => {
        assert.equal(orgId, 7);
        assert.equal(memberId, 11);
        assert.equal(role, "admin");
        return updated[0];
      },
      listOrganizationMembers: async () => updated,
    },
  });
  assert.equal(ok.ok, true);
  assert.deepEqual(ok.members, updated);
});

test("submitRemoveMember enforces authorization and refreshes members", async () => {
  let called = false;
  const adminTarget = { id: 2, user_id: 102, email: "a@acme.test", role: "admin", is_self: false };
  const blocked = await submitRemoveMember({
    organizationId: 7,
    orgContext: makeCtx("admin"),
    member: adminTarget,
    api: {
      removeOrganizationMember: async () => {
        called = true;
      },
      listOrganizationMembers: async () => [],
    },
  });
  assert.equal(called, false);
  assert.equal(blocked.ok, false);

  const viewerTarget = { id: 4, user_id: 104, email: "v@acme.test", role: "viewer", is_self: false };
  const ok = await submitRemoveMember({
    organizationId: 7,
    orgContext: makeCtx("admin"),
    member: viewerTarget,
    api: {
      removeOrganizationMember: async (orgId, membershipId) => {
        assert.equal(orgId, 7);
        assert.equal(membershipId, 4);
        return { deleted: true };
      },
      listOrganizationMembers: async () => [],
    },
  });
  assert.equal(ok.ok, true);
  assert.deepEqual(ok.members, []);
});

test("submitTransferOwnership passes target user_id, refreshes user/org context, and reloads data", async () => {
  let transferredToUserId = null;
  let orgRefreshed = false;
  const target = { id: 99, user_id: 505, email: "next@acme.test", role: "admin", is_self: false };

  const blocked = await submitTransferOwnership({
    organizationId: 7,
    orgContext: makeCtx("admin"),
    targetMember: target,
    api: {
      transferOrganizationOwnership: async () => ({}),
      listOrganizationMembers: async () => [],
      listOrganizationInvitations: async () => [],
    },
    refreshOrganizations: async () => {},
  });
  assert.equal(blocked.ok, false);

  const ok = await submitTransferOwnership({
    organizationId: 7,
    orgContext: makeCtx("owner"),
    targetMember: target,
    api: {
      transferOrganizationOwnership: async (orgId, newOwnerUserId) => {
        assert.equal(orgId, 7);
        transferredToUserId = newOwnerUserId;
        return { previous_owner_role: "admin", new_owner_role: "owner" };
      },
      listOrganizationMembers: async () => [{ ...target, role: "owner" }],
      listOrganizationInvitations: async () => [],
    },
    refreshOrganizations: async () => {
      orgRefreshed = true;
    },
  });
  assert.equal(ok.ok, true);
  assert.equal(transferredToUserId, 505);
  assert.equal(orgRefreshed, true);
  assert.equal(ok.members[0].role, "owner");
});

test("submitLeaveOrganization blocks owner locally, clears org selection, refreshes user, and resolves destination", async () => {
  let leaveCalled = false;
  const blockedOwner = await submitLeaveOrganization({
    organizationId: 7,
    orgContext: makeCtx("owner"),
    api: {
      leaveOrganization: async () => {
        leaveCalled = true;
      },
    },
    clearOrganizationSelection: () => {},
    refreshUser: async () => ({ organizations: [] }),
  });
  assert.equal(leaveCalled, false);
  assert.equal(blockedOwner.ok, false);

  let cleared = false;
  const multiOrgLeave = await submitLeaveOrganization({
    organizationId: 7,
    orgContext: makeCtx("recruiter"),
    api: {
      leaveOrganization: async (orgId) => {
        assert.equal(orgId, 7);
        return { organization_id: 7, left: true };
      },
    },
    clearOrganizationSelection: () => {
      cleared = true;
    },
    refreshUser: async () => ({ organizations: [{ id: 8, name: "Second Org", role: "viewer" }] }),
  });
  assert.equal(cleared, true);
  assert.equal(multiOrgLeave.ok, true);
  assert.equal(multiOrgLeave.destination, "/select-organization");

  const lastOrgLeave = await submitLeaveOrganization({
    organizationId: 7,
    orgContext: makeCtx("viewer"),
    api: {
      leaveOrganization: async () => ({ organization_id: 7, left: true }),
    },
    clearOrganizationSelection: () => {},
    refreshUser: async () => ({ organizations: [] }),
  });
  assert.equal(lastOrgLeave.ok, true);
  assert.equal(lastOrgLeave.destination, "/onboarding");
});

test("submitUpdateOrganization validates owner role and name, calls API, and refreshes organizations", async () => {
  let updatedCalled = false;
  const nonOwner = await submitUpdateOrganization({
    organizationId: 7,
    currentName: "Acme Co",
    nextName: "Acme Renamed",
    orgContext: makeCtx("admin"),
    api: {
      updateOrganization: async () => {
        updatedCalled = true;
      },
    },
  });
  assert.equal(updatedCalled, false);
  assert.equal(nonOwner.ok, false);

  let refreshed = false;
  let capturedPayload = null;
  const ok = await submitUpdateOrganization({
    organizationId: 7,
    currentName: "Acme Co",
    nextName: "  Acme Talent  ",
    orgContext: makeCtx("owner"),
    api: {
      updateOrganization: async (orgId, payload) => {
        assert.equal(orgId, 7);
        capturedPayload = payload;
        return { id: 7, name: payload.name, role: "owner" };
      },
    },
    refreshOrganizations: async () => {
      refreshed = true;
    },
  });
  assert.equal(ok.ok, true);
  assert.deepEqual(capturedPayload, { name: "Acme Talent" });
  assert.equal(refreshed, true);
});

test("submitDeleteOrganization checks confirmation, clears selection, and resolves post-delete route", async () => {
  let deletedCalled = false;
  const mismatch = await submitDeleteOrganization({
    organizationId: 7,
    organizationName: "Acme Co",
    confirmName: "Wrong Name",
    orgContext: makeCtx("owner"),
    api: {
      deleteOrganization: async () => {
        deletedCalled = true;
      },
    },
  });
  assert.equal(deletedCalled, false);
  assert.equal(mismatch.ok, false);

  let cleared = false;
  const ok = await submitDeleteOrganization({
    organizationId: 7,
    organizationName: "Acme Co",
    confirmName: "  Acme Co  ",
    orgContext: makeCtx("owner"),
    api: {
      deleteOrganization: async (orgId, payload) => {
        assert.equal(orgId, 7);
        assert.deepEqual(payload, { confirmName: "Acme Co" });
        return { id: 7, name: "Acme Co", deleted: true };
      },
    },
    clearOrganizationSelection: () => {
      cleared = true;
    },
    refreshUser: async () => ({ organizations: [] }),
  });
  assert.equal(ok.ok, true);
  assert.equal(cleared, true);
  assert.equal(ok.destination, "/onboarding");
});
