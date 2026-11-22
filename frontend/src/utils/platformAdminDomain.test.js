import assert from "node:assert/strict";
import test from "node:test";
import { resolvePlatformAdminRouteAccess } from "../context/routeAccessLogic.js";
import { canManageMembers, canTransferOwnership } from "./organizationDomain.js";
import {
  canAccessPlatformAdmin,
  canReactivateOrganization,
  canReviewOrganizationRequest,
  canSuspendOrganization,
  getOrganizationStatusMeta,
  getOwnershipRecoveryEligibility,
  getRequestStatusMeta,
  parseOrganizationIdInput,
  validateCreateOrganizationForm,
  validateOwnershipRecoveryForm,
  validateReviewNoteInput,
} from "./platformAdminDomain.js";

test("separates platform admin privileges from organization membership roles cleanly", () => {
  const zeroOrgPlatformAdmin = { id: 1, is_active: true, is_platform_admin: true, organizations: [] };
  const viewerPlatformAdmin = {
    id: 2,
    is_active: true,
    is_platform_admin: true,
    organizations: [{ id: 10, name: "Org A", role: "viewer" }],
  };
  const ordinaryOwner = {
    id: 3,
    is_active: true,
    is_platform_admin: false,
    organizations: [{ id: 10, name: "Org A", role: "owner" }],
  };
  const inactiveAdmin = { id: 4, is_active: false, is_platform_admin: true, organizations: [] };

  assert.equal(canAccessPlatformAdmin(zeroOrgPlatformAdmin), true);
  assert.equal(canAccessPlatformAdmin(viewerPlatformAdmin), true);
  assert.equal(canAccessPlatformAdmin(ordinaryOwner), false);
  assert.equal(canAccessPlatformAdmin(inactiveAdmin), false);
  assert.equal(canAccessPlatformAdmin(null), false);

  // Zero-org Platform Admin allowed into /admin without activeOrganization
  assert.deepEqual(
    resolvePlatformAdminRouteAccess({
      isBootstrapping: false,
      user: zeroOrgPlatformAdmin,
      activeOrganization: null,
      hasOrganizations: false,
    }),
    { action: "allow" },
  );

  // Ordinary organization Owner is denied /admin*
  assert.deepEqual(
    resolvePlatformAdminRouteAccess({
      isBootstrapping: false,
      user: ordinaryOwner,
      activeOrganization: { id: 10, name: "Org A", role: "owner" },
      hasOrganizations: true,
    }),
    { action: "deny", safeHome: "/workspace" },
  );

  // Platform Admin who is an org viewer still has NO org management/owner privileges
  const viewerOrgCtx = {
    activeOrganization: { id: 10, name: "Org A", role: "viewer" },
    activeRole: "viewer",
    isActiveOrgSuspended: false,
    isPlatformAdmin: true,
  };
  assert.equal(canManageMembers(viewerOrgCtx), false);
  assert.equal(canTransferOwnership(viewerOrgCtx), false);
});

test("maps request statuses including neutral non-pending fallback for unknown values", () => {
  assert.deepEqual(getRequestStatusMeta("pending"), {
    value: "pending",
    label: "Pending",
    variant: "warning",
    isPending: true,
    isTerminal: false,
  });
  assert.equal(getRequestStatusMeta("approved").variant, "success");
  assert.equal(getRequestStatusMeta("approved").isTerminal, true);
  assert.equal(getRequestStatusMeta("rejected").variant, "danger");
  assert.equal(getRequestStatusMeta("cancelled").variant, "neutral");

  const unknown = getRequestStatusMeta("escalated_v2");
  assert.equal(unknown.isPending, false);
  assert.equal(unknown.variant, "neutral");
  assert.equal(unknown.label, "escalated_v2");
  assert.equal(getRequestStatusMeta(null).label, "Unknown");
});

test("canReviewOrganizationRequest blocks non-admins, self-reviews, terminal statuses, and unknown statuses", () => {
  const admin = { id: 10, is_active: true, is_platform_admin: true };
  const owner = { id: 20, is_active: true, is_platform_admin: false };

  assert.equal(
    canReviewOrganizationRequest({ id: 1, requested_by: 99, status: "pending" }, admin).allowed,
    true,
  );
  assert.equal(
    canReviewOrganizationRequest({ id: 2, requested_by: 10, status: "pending" }, admin).allowed,
    false,
  );
  assert.equal(
    canReviewOrganizationRequest({ id: 3, requested_by: 99, status: "approved" }, admin).allowed,
    false,
  );
  assert.equal(
    canReviewOrganizationRequest({ id: 4, requested_by: 99, status: "mystery" }, admin).allowed,
    false,
  );
  assert.equal(
    canReviewOrganizationRequest({ id: 5, requested_by: 99, status: "pending" }, owner).allowed,
    false,
  );
});

test("validates review notes, organization creation form, and organization ID lookup", () => {
  assert.equal(validateReviewNoteInput("   ", { label: "Review note" }).value, null);
  assert.equal(validateReviewNoteInput("x".repeat(501), { label: "Review note" }).valid, false);
  assert.equal(validateReviewNoteInput("  Approved ", { label: "Review note" }).value, "Approved");

  const badName = validateCreateOrganizationForm({ name: "   ", ownerEmail: "" });
  assert.equal(badName.valid, false);
  assert.ok(badName.errors.name);

  const badEmail = validateCreateOrganizationForm({ name: "Acme", ownerEmail: "not-valid" });
  assert.equal(badEmail.valid, false);
  assert.ok(badEmail.errors.ownerEmail);

  const noOwnerOk = validateCreateOrganizationForm({ name: "  New Co ", ownerEmail: "" });
  assert.equal(noOwnerOk.valid, true);
  assert.deepEqual(noOwnerOk.payload, { name: "New Co", ownerEmail: null });

  const withOwnerOk = validateCreateOrganizationForm({ name: "New Co", ownerEmail: " Lead@Acme.Test " });
  assert.equal(withOwnerOk.valid, true);
  assert.deepEqual(withOwnerOk.payload, { name: "New Co", ownerEmail: "lead@acme.test" });

  assert.deepEqual(parseOrganizationIdInput("42"), { valid: true, organizationId: 42, error: "" });
  assert.equal(parseOrganizationIdInput("0").valid, false);
  assert.equal(parseOrganizationIdInput("-3").valid, false);
  assert.equal(parseOrganizationIdInput("abc").valid, false);
});

test("handles organization status transitions and ownership recovery eligibility strictly", () => {
  assert.equal(getOrganizationStatusMeta("active").isActive, true);
  assert.equal(getOrganizationStatusMeta("suspended").isSuspended, true);
  assert.equal(getOrganizationStatusMeta("weird").isActive, false);
  assert.equal(getOrganizationStatusMeta("weird").isSuspended, false);

  const activeOrg = { id: 5, status: "active", current_owner_user_id: 10, current_owner_is_active: true };
  const suspendedInactiveOwnerOrg = {
    id: 5,
    status: "suspended",
    current_owner_user_id: 10,
    current_owner_is_active: false,
  };
  const orphanOrg = { id: 6, status: "active", current_owner_user_id: null, current_owner_is_active: null };

  assert.equal(canSuspendOrganization(activeOrg), true);
  assert.equal(canReactivateOrganization(activeOrg), false);
  assert.equal(canSuspendOrganization(suspendedInactiveOwnerOrg), false);
  assert.equal(canReactivateOrganization(suspendedInactiveOwnerOrg), true);

  assert.equal(getOwnershipRecoveryEligibility(activeOrg).eligible, false);
  assert.equal(getOwnershipRecoveryEligibility(orphanOrg).eligible, false);
  assert.equal(getOwnershipRecoveryEligibility(suspendedInactiveOwnerOrg).eligible, true);

  const sameOwnerErr = validateOwnershipRecoveryForm(
    { newOwnerUserId: "10", reason: "Recover" },
    suspendedInactiveOwnerOrg,
  );
  assert.equal(sameOwnerErr.valid, false);
  assert.ok(sameOwnerErr.errors.newOwnerUserId);

  const validRecovery = validateOwnershipRecoveryForm(
    { newOwnerUserId: "22", reason: "  Former owner departed  " },
    suspendedInactiveOwnerOrg,
  );
  assert.equal(validRecovery.valid, true);
  assert.deepEqual(validRecovery.payload, {
    newOwnerUserId: 22,
    reason: "Former owner departed",
  });
});
