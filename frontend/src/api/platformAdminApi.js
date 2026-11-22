import apiClient from "./client.js";

/**
 * Platform Admin API client covering verified endpoints in:
 * - backend/app/routers/organization_requests.py
 * - backend/app/routers/organizations.py
 *
 * Every Platform Admin endpoint is global to platform governance and MUST pass
 * `{ skipOrgHeader: true }` so no active organization X-Organization-ID header is
 * attached and target-organization 409 responses never falsely flag the caller's
 * active workspace as suspended.
 */

const VALID_REQUEST_STATUSES = new Set(["pending", "approved", "rejected", "cancelled"]);
const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const ORG_NAME_MAX_LENGTH = 160;
const NOTE_MAX_LENGTH = 500;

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

function normalizeOptionalNote(rawText, label) {
  if (rawText === null || rawText === undefined) return null;
  if (typeof rawText !== "string") {
    throw new Error(`${label} must be text.`);
  }
  const trimmed = rawText.trim();
  if (!trimmed) return null;
  if (trimmed.length > NOTE_MAX_LENGTH) {
    throw new Error(`${label} must be ${NOTE_MAX_LENGTH} characters or fewer.`);
  }
  return trimmed;
}

function normalizeOrganizationName(rawName) {
  if (typeof rawName !== "string") {
    throw new Error("Organization name is required.");
  }
  const trimmed = rawName.trim();
  if (!trimmed) {
    throw new Error("Organization name is required.");
  }
  if (trimmed.length > ORG_NAME_MAX_LENGTH) {
    throw new Error(`Organization name must be ${ORG_NAME_MAX_LENGTH} characters or fewer.`);
  }
  return trimmed;
}

function normalizeOptionalOwnerEmail(rawEmail) {
  if (rawEmail === null || rawEmail === undefined) return null;
  if (typeof rawEmail !== "string") {
    throw new Error("Invalid initial owner email address.");
  }
  const trimmed = rawEmail.trim().toLowerCase();
  if (!trimmed) return null;
  if (!EMAIL_PATTERN.test(trimmed)) {
    throw new Error("Invalid initial owner email address.");
  }
  return trimmed;
}

export async function listAdminOrganizationRequests({ status } = {}, client = apiClient) {
  const config = { skipOrgHeader: true };
  if (status !== null && status !== undefined && String(status).trim() !== "") {
    const normalizedStatus = String(status).trim().toLowerCase();
    if (!VALID_REQUEST_STATUSES.has(normalizedStatus)) {
      throw new Error("Invalid request status filter.");
    }
    config.params = { status: normalizedStatus };
  }

  const { data } = await client.get("/organization-requests/", config);
  return Array.isArray(data) ? data : [];
}

export async function getAdminOrganizationRequest(requestId, client = apiClient) {
  const id = normalizePositiveIntId(requestId, "request ID");
  const { data } = await client.get(`/organization-requests/${id}`, {
    skipOrgHeader: true,
  });
  return data;
}

export async function approveAdminOrganizationRequest(
  requestId,
  { reviewNote } = {},
  client = apiClient,
) {
  const id = normalizePositiveIntId(requestId, "request ID");
  const note = normalizeOptionalNote(reviewNote, "Review note");
  const payload = note !== null ? { review_note: note } : {};
  const { data } = await client.post(
    `/organization-requests/${id}/approve`,
    payload,
    { skipOrgHeader: true },
  );
  return data;
}

export async function rejectAdminOrganizationRequest(
  requestId,
  { reason } = {},
  client = apiClient,
) {
  const id = normalizePositiveIntId(requestId, "request ID");
  const cleanReason = normalizeOptionalNote(reason, "Rejection reason");
  const payload = cleanReason !== null ? { reason: cleanReason } : {};
  const { data } = await client.post(
    `/organization-requests/${id}/reject`,
    payload,
    { skipOrgHeader: true },
  );
  return data;
}

export async function createPlatformOrganization(
  { name, ownerEmail } = {},
  client = apiClient,
) {
  const cleanName = normalizeOrganizationName(name);
  const cleanOwnerEmail = normalizeOptionalOwnerEmail(ownerEmail);
  const payload = cleanOwnerEmail !== null
    ? { name: cleanName, owner_email: cleanOwnerEmail }
    : { name: cleanName };

  const { data } = await client.post("/organizations/", payload, {
    skipOrgHeader: true,
  });
  return data;
}

export async function getOrganizationGovernanceStatus(organizationId, client = apiClient) {
  const orgId = normalizePositiveIntId(organizationId, "organization ID");
  const { data } = await client.get(`/organizations/${orgId}/status`, {
    skipOrgHeader: true,
  });
  return data;
}

export async function suspendPlatformOrganization(organizationId, client = apiClient) {
  const orgId = normalizePositiveIntId(organizationId, "organization ID");
  const { data } = await client.post(
    `/organizations/${orgId}/suspend`,
    null,
    { skipOrgHeader: true },
  );
  return data;
}

export async function reactivatePlatformOrganization(organizationId, client = apiClient) {
  const orgId = normalizePositiveIntId(organizationId, "organization ID");
  const { data } = await client.post(
    `/organizations/${orgId}/reactivate`,
    null,
    { skipOrgHeader: true },
  );
  return data;
}

export async function recoverOrganizationOwnership(
  organizationId,
  { newOwnerUserId, reason } = {},
  client = apiClient,
) {
  const orgId = normalizePositiveIntId(organizationId, "organization ID");
  const targetUserId = normalizePositiveIntId(newOwnerUserId, "new owner user ID");
  const cleanReason = normalizeOptionalNote(reason, "Recovery reason");
  const payload = cleanReason !== null
    ? { new_owner_user_id: targetUserId, reason: cleanReason }
    : { new_owner_user_id: targetUserId };

  const { data } = await client.post(
    `/organizations/${orgId}/recover-ownership`,
    payload,
    { skipOrgHeader: true },
  );
  return data;
}
