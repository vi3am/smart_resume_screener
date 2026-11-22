import assert from "node:assert/strict";
import test from "node:test";
import {
  inspectOrganizationStatus,
  loadOrganizationRequestDetail,
  loadOrganizationRequestsQueue,
  loadPendingRequestCount,
  submitApproveRequest,
  submitCreateOrganization,
  submitReactivateOrganization,
  submitRecoverOwnership,
  submitRejectRequest,
  submitSuspendOrganization,
} from "./platformAdminWorkflow.js";

const PLATFORM_ADMIN = { id: 100, email: "pa@platform.test", is_active: true, is_platform_admin: true };
const ORDINARY_OWNER = { id: 200, email: "owner@acme.test", is_active: true, is_platform_admin: false };

test("loadPendingRequestCount fetches pending requests only and reports count or error cleanly", async () => {
  const ok = await loadPendingRequestCount({
    api: {
      listAdminOrganizationRequests: async ({ status }) => {
        assert.equal(status, "pending");
        return [{ id: 1 }, { id: 2 }];
      },
    },
  });
  assert.deepEqual(ok, { count: 2, error: "" });

  const fail = await loadPendingRequestCount({
    api: {
      listAdminOrganizationRequests: async () => {
        throw { response: { status: 403, data: { detail: "Platform administrator privileges are required" } } };
      },
    },
  });
  assert.equal(fail.count, null);
  assert.equal(fail.error, "Platform administrator privileges are required");
});

test("loadOrganizationRequestsQueue and loadOrganizationRequestDetail fetch verified endpoints and propagate errors", async () => {
  const queue = await loadOrganizationRequestsQueue({
    statusFilter: "pending",
    api: {
      listAdminOrganizationRequests: async ({ status }) => {
        assert.equal(status, "pending");
        return [{ id: 5, organization_name: "Alpha", status: "pending" }];
      },
    },
  });
  assert.equal(queue.error, "");
  assert.equal(queue.requests.length, 1);

  const detail = await loadOrganizationRequestDetail({
    requestId: 5,
    api: {
      getAdminOrganizationRequest: async (id) => {
        assert.equal(id, 5);
        return { id: 5, organization_name: "Alpha", status: "pending" };
      },
    },
  });
  assert.equal(detail.error, "");
  assert.equal(detail.request.id, 5);

  const notFound = await loadOrganizationRequestDetail({
    requestId: 999,
    api: {
      getAdminOrganizationRequest: async () => {
        throw { response: { status: 404, data: { detail: "Organization request not found" } } };
      },
    },
  });
  assert.equal(notFound.request, null);
  assert.equal(notFound.error, "Organization request not found");
});

test("submitApproveRequest blocks self-review/non-pending locally, submits exact note, and refreshes queue", async () => {
  let approveCalled = 0;
  const selfBlocked = await submitApproveRequest({
    request: { id: 9, requested_by: 100, status: "pending", organization_name: "Own Org" },
    reviewNote: "Approve",
    currentUser: PLATFORM_ADMIN,
    statusFilter: "",
    api: {
      approveAdminOrganizationRequest: async () => {
        approveCalled += 1;
        return {};
      },
      listAdminOrganizationRequests: async () => [],
    },
  });
  assert.equal(approveCalled, 0);
  assert.equal(selfBlocked.ok, false);

  const updatedReq = {
    id: 10,
    requested_by: 55,
    organization_name: "Beta Co",
    status: "approved",
    organization_id: 77,
    review_note: "Verified",
  };
  const ok = await submitApproveRequest({
    request: { id: 10, requested_by: 55, status: "pending", organization_name: "Beta Co" },
    reviewNote: "  Verified ",
    currentUser: PLATFORM_ADMIN,
    statusFilter: "pending",
    api: {
      approveAdminOrganizationRequest: async (id, { reviewNote }) => {
        assert.equal(id, 10);
        assert.equal(reviewNote, "Verified");
        return updatedReq;
      },
      listAdminOrganizationRequests: async ({ status }) => {
        assert.equal(status, "pending");
        return [];
      },
    },
  });
  assert.equal(ok.ok, true);
  assert.equal(ok.request.organization_id, 77);
  assert.deepEqual(ok.requests, []);
});

test("submitRejectRequest blocks non-admins and terminal statuses, sends { reason }, and refreshes queue", async () => {
  let rejectCalled = 0;
  const blocked = await submitRejectRequest({
    request: { id: 10, requested_by: 55, status: "pending" },
    reason: "No",
    currentUser: ORDINARY_OWNER,
    api: {
      rejectAdminOrganizationRequest: async () => {
        rejectCalled += 1;
      },
      listAdminOrganizationRequests: async () => [],
    },
  });
  assert.equal(rejectCalled, 0);
  assert.equal(blocked.ok, false);

  const rejectedReq = { id: 10, status: "rejected", review_note: "Insufficient info" };
  const ok = await submitRejectRequest({
    request: { id: 10, requested_by: 55, status: "pending" },
    reason: "Insufficient info",
    currentUser: PLATFORM_ADMIN,
    statusFilter: "",
    api: {
      rejectAdminOrganizationRequest: async (id, { reason }) => {
        assert.equal(id, 10);
        assert.equal(reason, "Insufficient info");
        return rejectedReq;
      },
      listAdminOrganizationRequests: async () => [rejectedReq],
    },
  });
  assert.equal(ok.ok, true);
  assert.equal(ok.request.status, "rejected");
  assert.deepEqual(ok.requests, [rejectedReq]);
});

test("submitCreateOrganization validates form, calls POST /organizations/, and refreshes user memberships", async () => {
  let refreshed = false;
  const bad = await submitCreateOrganization({
    name: " ",
    ownerEmail: "bad",
    api: {
      createPlatformOrganization: async () => {
        throw new Error("Should not call API");
      },
    },
  });
  assert.equal(bad.ok, false);
  assert.ok(bad.fieldErrors.name);
  assert.ok(bad.fieldErrors.ownerEmail);

  const created = { id: 88, name: "New Workspace", role: "owner", created_at: "2026-11-21T10:00:00Z" };
  const ok = await submitCreateOrganization({
    name: "  New Workspace ",
    ownerEmail: "",
    api: {
      createPlatformOrganization: async (payload) => {
        assert.deepEqual(payload, { name: "New Workspace", ownerEmail: null });
        return created;
      },
    },
    refreshUser: async () => {
      refreshed = true;
    },
  });
  assert.equal(ok.ok, true);
  assert.deepEqual(ok.organization, created);
  assert.equal(refreshed, true);
});

test("inspect, suspend, reactivate, and recover-ownership workflows enforce state guards and refresh status", async () => {
  const invalidLookup = await inspectOrganizationStatus({
    rawOrganizationId: "abc",
    api: {
      getOrganizationGovernanceStatus: async () => {
        throw new Error("Should not reach API");
      },
    },
  });
  assert.equal(invalidLookup.ok, false);

  const activeStatus = {
    id: 14,
    name: "Target Org",
    status: "active",
    current_owner_user_id: 22,
    current_owner_is_active: true,
  };
  const found = await inspectOrganizationStatus({
    rawOrganizationId: "14",
    api: {
      getOrganizationGovernanceStatus: async (id) => {
        assert.equal(id, 14);
        return activeStatus;
      },
    },
  });
  assert.equal(found.ok, true);
  assert.deepEqual(found.statusData, activeStatus);

  // Suspend active -> suspended
  const suspendedStatus = { ...activeStatus, status: "suspended", current_owner_is_active: false };
  const suspended = await submitSuspendOrganization({
    orgStatus: activeStatus,
    api: {
      suspendPlatformOrganization: async (id) => {
        assert.equal(id, 14);
        return suspendedStatus;
      },
    },
  });
  assert.equal(suspended.ok, true);
  assert.equal(suspended.statusData.status, "suspended");

  // Cannot reactivate an already active org
  const invalidReactivate = await submitReactivateOrganization({
    orgStatus: activeStatus,
    api: {
      reactivatePlatformOrganization: async () => {
        throw new Error("Should not call API");
      },
    },
  });
  assert.equal(invalidReactivate.ok, false);

  // Recover ownership only when owner is inactive; reloads fresh status
  const activeRecoveryBlocked = await submitRecoverOwnership({
    orgStatus: activeStatus,
    newOwnerUserId: "33",
    reason: "Test",
    api: {
      recoverOrganizationOwnership: async () => {
        throw new Error("Should not call API");
      },
    },
  });
  assert.equal(activeRecoveryBlocked.ok, false);

  const recoveryResult = {
    id: 5,
    organization_id: 14,
    previous_owner_user_id: 22,
    previous_owner_role: "admin",
    new_owner_user_id: 33,
    new_owner_role: "owner",
    recovered_by: 100,
    reason: "Former owner disabled",
    recovered_at: "2026-11-21T16:00:00Z",
  };
  const refreshedAfterRecovery = {
    ...suspendedStatus,
    current_owner_user_id: 33,
    current_owner_is_active: true,
  };
  const recoveryOk = await submitRecoverOwnership({
    orgStatus: suspendedStatus,
    newOwnerUserId: "33",
    reason: "Former owner disabled",
    api: {
      recoverOrganizationOwnership: async (orgId, payload) => {
        assert.equal(orgId, 14);
        assert.deepEqual(payload, { newOwnerUserId: 33, reason: "Former owner disabled" });
        return recoveryResult;
      },
      getOrganizationGovernanceStatus: async (orgId) => {
        assert.equal(orgId, 14);
        return refreshedAfterRecovery;
      },
    },
  });
  assert.equal(recoveryOk.ok, true);
  assert.deepEqual(recoveryOk.recovery, recoveryResult);
  assert.equal(recoveryOk.statusData.current_owner_user_id, 33);
  assert.equal(recoveryOk.statusData.current_owner_is_active, true);
});
