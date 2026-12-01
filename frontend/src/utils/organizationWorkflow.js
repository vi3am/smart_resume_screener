import { extractApiError } from "../api/errorMessage.js";
import * as defaultOrgApi from "../api/organizationsApi.js";
import {
  canChangeMemberRole,
  canDeleteOrganization,
  canLeaveOrganization,
  canRemoveMember,
  canRevokeInvitation,
  canTransferOwnership,
  canUpdateOrganization,
  canViewInvitations,
  getAssignableRolesForMember,
  getEligibleOwnershipTransferTargets,
  normalizeOrganizationRole,
  resolvePostLeaveDestination,
  validateInviteForm,
  validateOrganizationName,
} from "./organizationDomain.js";

/**
 * Framework-independent workflows for organization management mutations
 * and state refreshes. Keeps UI components thin and independently testable.
 */

async function safeListInvitations(api, organizationId) {
  try {
    const invitations = await api.listOrganizationInvitations(organizationId);
    return { invitations, invitationsError: "" };
  } catch (error) {
    return {
      invitations: [],
      invitationsError: extractApiError(error, "Unable to load pending invitations.").message,
    };
  }
}

async function safeListMembers(api, organizationId) {
  try {
    const members = await api.listOrganizationMembers(organizationId);
    return { members, membersError: "" };
  } catch (error) {
    return {
      members: [],
      membersError: extractApiError(error, "Unable to load organization members.").message,
    };
  }
}

export async function loadOrganizationManagementData({
  organizationId,
  orgContext,
  api = defaultOrgApi,
}) {
  const canSeeInvites = canViewInvitations(orgContext);

  const [membersResult, invitationsResult] = await Promise.all([
    safeListMembers(api, organizationId),
    canSeeInvites
      ? safeListInvitations(api, organizationId)
      : Promise.resolve({ invitations: [], invitationsError: "" }),
  ]);

  return {
    members: membersResult.members,
    membersError: membersResult.membersError,
    invitations: invitationsResult.invitations,
    invitationsError: invitationsResult.invitationsError,
  };
}

export async function submitCreateInvitation({
  organizationId,
  orgContext,
  email,
  role,
  api = defaultOrgApi,
}) {
  const validation = validateInviteForm({ email, role }, orgContext);
  if (!validation.valid) {
    return {
      ok: false,
      fieldErrors: validation.errors,
      errorMessage: validation.errors.email || validation.errors.role || "Check the invitation form fields.",
    };
  }

  try {
    const createdInvitation = await api.createOrganizationInvitation(
      organizationId,
      validation.payload,
    );
    const { invitations, invitationsError } = await safeListInvitations(api, organizationId);
    return {
      ok: true,
      createdInvitation,
      invitations,
      invitationsError,
    };
  } catch (error) {
    const parsed = extractApiError(error, "Unable to create the invitation.");
    return {
      ok: false,
      fieldErrors: parsed.fieldErrors ?? {},
      errorMessage: parsed.message,
      status: parsed.status,
    };
  }
}

export async function submitRevokeInvitation({
  organizationId,
  orgContext,
  invitation,
  api = defaultOrgApi,
}) {
  if (!canRevokeInvitation(orgContext, invitation)) {
    return {
      ok: false,
      errorMessage: "Your organization role does not permit revoking this invitation.",
    };
  }

  try {
    await api.revokeOrganizationInvitation(organizationId, invitation.id);
    const { invitations, invitationsError } = await safeListInvitations(api, organizationId);
    return { ok: true, invitations, invitationsError };
  } catch (error) {
    const parsed = extractApiError(error, "Unable to revoke this invitation.");
    return { ok: false, errorMessage: parsed.message, status: parsed.status };
  }
}

export async function submitUpdateMemberRole({
  organizationId,
  orgContext,
  member,
  nextRole,
  api = defaultOrgApi,
}) {
  const normalizedNext = normalizeOrganizationRole(nextRole);
  const currentRole = normalizeOrganizationRole(member?.role);
  const assignable = getAssignableRolesForMember(orgContext, member);

  if (!canChangeMemberRole(orgContext, member) || !normalizedNext || !assignable.includes(normalizedNext)) {
    return {
      ok: false,
      errorMessage: "Your organization role does not allow assigning this role.",
    };
  }

  if (normalizedNext === currentRole) {
    return {
      ok: false,
      errorMessage: "Select a different role to update this member.",
    };
  }

  try {
    await api.updateOrganizationMemberRole(organizationId, member.id, normalizedNext);
    const { members, membersError } = await safeListMembers(api, organizationId);
    return { ok: true, members, membersError };
  } catch (error) {
    const parsed = extractApiError(error, "Unable to update member role.");
    return { ok: false, errorMessage: parsed.message, status: parsed.status };
  }
}

export async function submitRemoveMember({
  organizationId,
  orgContext,
  member,
  api = defaultOrgApi,
}) {
  if (!canRemoveMember(orgContext, member)) {
    return {
      ok: false,
      errorMessage: "Your organization role does not permit removing this member.",
    };
  }

  try {
    await api.removeOrganizationMember(organizationId, member.id);
    const { members, membersError } = await safeListMembers(api, organizationId);
    return { ok: true, members, membersError };
  } catch (error) {
    const parsed = extractApiError(error, "Unable to remove this member.");
    return { ok: false, errorMessage: parsed.message, status: parsed.status };
  }
}

export async function submitTransferOwnership({
  organizationId,
  orgContext,
  targetMember,
  api = defaultOrgApi,
  refreshOrganizations,
  reloadLists = true,
}) {
  if (!canTransferOwnership(orgContext)) {
    return {
      ok: false,
      errorMessage: "Only the organization owner can transfer ownership.",
    };
  }

  const eligible = getEligibleOwnershipTransferTargets([targetMember], orgContext);
  if (eligible.length !== 1) {
    return {
      ok: false,
      errorMessage: "Select an eligible member to receive ownership.",
    };
  }

  try {
    const result = await api.transferOrganizationOwnership(
      organizationId,
      targetMember.user_id,
    );
    if (typeof refreshOrganizations === "function") {
      await refreshOrganizations();
    }
    if (!reloadLists) {
      return { ok: true, result };
    }
    // After transfer, the former owner becomes admin, who still retains read access
    // to both members and pending invitations.
    const [membersResult, invitationsResult] = await Promise.all([
      safeListMembers(api, organizationId),
      safeListInvitations(api, organizationId),
    ]);
    return {
      ok: true,
      result,
      members: membersResult.members,
      membersError: membersResult.membersError,
      invitations: invitationsResult.invitations,
      invitationsError: invitationsResult.invitationsError,
    };
  } catch (error) {
    const parsed = extractApiError(error, "Unable to transfer organization ownership.");
    return { ok: false, errorMessage: parsed.message, status: parsed.status };
  }
}

export async function submitLeaveOrganization({
  organizationId,
  orgContext,
  api = defaultOrgApi,
  clearOrganizationSelection,
  refreshUser,
}) {
  if (!canLeaveOrganization(orgContext)) {
    return {
      ok: false,
      errorMessage:
        normalizeOrganizationRole(orgContext?.activeRole ?? orgContext?.activeOrganization?.role) === "owner"
          ? "Transfer organization ownership before leaving the organization."
          : "You cannot leave this organization in its current state.",
    };
  }

  try {
    await api.leaveOrganization(organizationId);
  } catch (error) {
    const parsed = extractApiError(error, "Unable to leave this organization.");
    return { ok: false, errorMessage: parsed.message, status: parsed.status };
  }

  clearOrganizationSelection?.();

  try {
    const freshProfile = await refreshUser?.();
    const remainingOrganizations = Array.isArray(freshProfile?.organizations)
      ? freshProfile.organizations
      : [];
    return {
      ok: true,
      destination: resolvePostLeaveDestination(remainingOrganizations),
    };
  } catch {
    return { ok: true, destination: "/select-organization" };
  }
}

export async function submitUpdateOrganization({
  organizationId,
  currentName = "",
  nextName,
  orgContext,
  api = defaultOrgApi,
  refreshOrganizations,
}) {
  if (!canUpdateOrganization(orgContext)) {
    return {
      ok: false,
      errorMessage: "Only the active organization owner can rename this organization.",
    };
  }

  const validation = validateOrganizationName(nextName, currentName);
  if (!validation.valid) {
    return {
      ok: false,
      errorMessage: validation.error,
    };
  }

  try {
    const organization = await api.updateOrganization(organizationId, {
      name: validation.value,
    });
    if (typeof refreshOrganizations === "function") {
      await refreshOrganizations();
    }
    return { ok: true, organization };
  } catch (error) {
    const parsed = extractApiError(error, "Unable to update organization name.");
    return { ok: false, errorMessage: parsed.message, status: parsed.status };
  }
}

export async function submitDeleteOrganization({
  organizationId,
  organizationName = "",
  confirmName,
  orgContext,
  api = defaultOrgApi,
  clearOrganizationSelection,
  refreshUser,
}) {
  if (!canDeleteOrganization(orgContext)) {
    return {
      ok: false,
      errorMessage: "Only the active organization owner can delete this organization.",
    };
  }

  const trimmedConfirm = typeof confirmName === "string" ? confirmName.trim() : "";
  const trimmedOrgName = typeof organizationName === "string" ? organizationName.trim() : "";
  if (!trimmedConfirm || (trimmedOrgName && trimmedConfirm !== trimmedOrgName)) {
    return {
      ok: false,
      errorMessage: "Type the exact organization name to confirm deletion.",
    };
  }

  try {
    await api.deleteOrganization(organizationId, { confirmName: trimmedConfirm });
  } catch (error) {
    const parsed = extractApiError(error, "Unable to delete this organization.");
    return { ok: false, errorMessage: parsed.message, status: parsed.status };
  }

  clearOrganizationSelection?.();

  try {
    const freshProfile = await refreshUser?.();
    const remainingOrganizations = Array.isArray(freshProfile?.organizations)
      ? freshProfile.organizations
      : [];
    return {
      ok: true,
      destination: resolvePostLeaveDestination(remainingOrganizations),
    };
  } catch {
    return { ok: true, destination: "/select-organization" };
  }
}
