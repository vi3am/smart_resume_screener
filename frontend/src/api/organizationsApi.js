import apiClient from "./client.js";

/**
 * Organization member, invitation, role, ownership, and leave API client.
 *
 * Uses the shared apiClient instance so Authorization, matching X-Organization-ID
 * header, 401 token refresh rotation, and 409 suspension tracking work consistently.
 */

const ASSIGNABLE_ROLES = new Set(["admin", "recruiter", "viewer"]);
const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function normalizePositiveIntId(rawId, label) {
  if (rawId === null || rawId === undefined) {
    throw new Error(`Invalid ${label}.`);
  }
  const normalized = String(rawId).trim();
  if (!/^\d+$/.test(normalized) || Number(normalized) <= 0) {
    throw new Error(`Invalid ${label}.`);
  }
  return Number(normalized);
}

function normalizeInvitationId(rawId) {
  if (typeof rawId !== "string") {
    throw new Error("Invalid invitation ID.");
  }
  const normalized = rawId.trim();
  if (!normalized) {
    throw new Error("Invalid invitation ID.");
  }
  return encodeURIComponent(normalized);
}

function normalizeRoleParam(role) {
  if (typeof role !== "string") {
    throw new Error("Invalid organization role.");
  }
  const normalized = role.trim().toLowerCase();
  if (!ASSIGNABLE_ROLES.has(normalized)) {
    throw new Error("Invalid organization role.");
  }
  return normalized;
}

function normalizeEmailInput(email) {
  if (typeof email !== "string") {
    throw new Error("Invalid email address.");
  }
  const normalized = email.trim().toLowerCase();
  if (!normalized || !EMAIL_PATTERN.test(normalized)) {
    throw new Error("Invalid email address.");
  }
  return normalized;
}

function normalizeOrganizationName(rawName, label = "organization name") {
  if (typeof rawName !== "string") {
    throw new Error(`Invalid ${label}.`);
  }
  const normalized = rawName.trim();
  if (!normalized || normalized.length > 160) {
    throw new Error(`Invalid ${label}.`);
  }
  return normalized;
}

export async function getOrganizationQuota(client = apiClient) {
  const { data } = await client.get("/organizations/quota", {
    skipOrgHeader: true,
  });
  return data;
}

export async function createOrganization(payload, client = apiClient) {
  const name = normalizeOrganizationName(payload?.name, "organization name");
  const { data } = await client.post(
    "/organizations/",
    { name },
    { skipOrgHeader: true },
  );
  return data;
}

export async function listOrganizationMembers(organizationId, client = apiClient) {
  const orgId = normalizePositiveIntId(organizationId, "organization ID");
  const { data } = await client.get(`/organizations/${orgId}/members`);
  return Array.isArray(data) ? data : [];
}

export async function listOrganizationInvitations(organizationId, client = apiClient) {
  const orgId = normalizePositiveIntId(organizationId, "organization ID");
  const { data } = await client.get(`/organizations/${orgId}/invitations`);
  return Array.isArray(data) ? data : [];
}

export async function createOrganizationInvitation(
  organizationId,
  payload,
  client = apiClient,
) {
  const orgId = normalizePositiveIntId(organizationId, "organization ID");
  const email = normalizeEmailInput(payload?.email);
  const role = normalizeRoleParam(payload?.role);
  const { data } = await client.post(`/organizations/${orgId}/invitations`, {
    email,
    role,
  });
  return data;
}

export async function revokeOrganizationInvitation(
  organizationId,
  invitationId,
  client = apiClient,
) {
  const orgId = normalizePositiveIntId(organizationId, "organization ID");
  const safeInvitationId = normalizeInvitationId(invitationId);
  const { data } = await client.delete(
    `/organizations/${orgId}/invitations/${safeInvitationId}`,
  );
  return data;
}

export async function updateOrganizationMemberRole(
  organizationId,
  membershipId,
  role,
  client = apiClient,
) {
  const orgId = normalizePositiveIntId(organizationId, "organization ID");
  const memberId = normalizePositiveIntId(membershipId, "membership ID");
  const normalizedRole = normalizeRoleParam(role);
  const { data } = await client.patch(
    `/organizations/${orgId}/members/${memberId}`,
    null,
    { params: { role: normalizedRole } },
  );
  return data;
}

export async function removeOrganizationMember(
  organizationId,
  membershipId,
  client = apiClient,
) {
  const orgId = normalizePositiveIntId(organizationId, "organization ID");
  const memberId = normalizePositiveIntId(membershipId, "membership ID");
  const { data } = await client.delete(
    `/organizations/${orgId}/members/${memberId}`,
  );
  return data;
}

export async function transferOrganizationOwnership(
  organizationId,
  newOwnerUserId,
  client = apiClient,
) {
  const orgId = normalizePositiveIntId(organizationId, "organization ID");
  const userId = normalizePositiveIntId(newOwnerUserId, "user ID");
  const { data } = await client.post(
    `/organizations/${orgId}/transfer-ownership`,
    { new_owner_user_id: userId },
  );
  return data;
}

export async function leaveOrganization(organizationId, client = apiClient) {
  const orgId = normalizePositiveIntId(organizationId, "organization ID");
  const { data } = await client.delete(`/organizations/${orgId}/leave`);
  return data;
}

export async function updateOrganization(organizationId, payload, client = apiClient) {
  const orgId = normalizePositiveIntId(organizationId, "organization ID");
  const name = normalizeOrganizationName(payload?.name, "organization name");
  const { data } = await client.patch(`/organizations/${orgId}`, { name });
  return data;
}

export async function deleteOrganization(organizationId, payload, client = apiClient) {
  const orgId = normalizePositiveIntId(organizationId, "organization ID");
  const confirmName = normalizeOrganizationName(
    payload?.confirmName ?? payload?.confirm_name,
    "confirmation name",
  );
  const { data } = await client.delete(`/organizations/${orgId}`, {
    data: { confirm_name: confirmName },
  });
  return data;
}
