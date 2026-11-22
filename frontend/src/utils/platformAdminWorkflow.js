import { extractApiError } from "../api/errorMessage.js";
import * as defaultAdminApi from "../api/platformAdminApi.js";
import {
  canReactivateOrganization,
  canReviewOrganizationRequest,
  canSuspendOrganization,
  getOwnershipRecoveryEligibility,
  parseOrganizationIdInput,
  validateCreateOrganizationForm,
  validateOwnershipRecoveryForm,
  validateReviewNoteInput,
} from "./platformAdminDomain.js";

/**
 * Framework-independent workflow orchestration for Platform Admin governance
 * and organization request management.
 */

export async function loadPendingRequestCount({ api = defaultAdminApi } = {}) {
  try {
    const pending = await api.listAdminOrganizationRequests({ status: "pending" });
    return { count: pending.length, error: "" };
  } catch (error) {
    return {
      count: null,
      error: extractApiError(error, "Unable to load pending request count.").message,
    };
  }
}

export async function loadOrganizationRequestsQueue({
  statusFilter = "",
  api = defaultAdminApi,
} = {}) {
  try {
    const requests = await api.listAdminOrganizationRequests(
      statusFilter ? { status: statusFilter } : {},
    );
    return { requests, error: "" };
  } catch (error) {
    return {
      requests: [],
      error: extractApiError(error, "Unable to load organization requests.").message,
    };
  }
}

export async function loadOrganizationRequestDetail({
  requestId,
  api = defaultAdminApi,
} = {}) {
  try {
    const request = await api.getAdminOrganizationRequest(requestId);
    return { request, error: "" };
  } catch (error) {
    return {
      request: null,
      error: extractApiError(error, "Unable to load request details.").message,
    };
  }
}

async function executeRequestDecision({
  mode,
  request,
  noteText,
  currentUser,
  statusFilter = "",
  api,
}) {
  const eligibility = canReviewOrganizationRequest(request, currentUser);
  if (!eligibility.allowed) {
    return { ok: false, errorMessage: eligibility.reason };
  }

  const noteLabel = mode === "approve" ? "Review note" : "Rejection reason";
  const noteCheck = validateReviewNoteInput(noteText, { label: noteLabel });
  if (!noteCheck.valid) {
    return { ok: false, errorMessage: noteCheck.error };
  }

  try {
    const updatedRequest = mode === "approve"
      ? await api.approveAdminOrganizationRequest(request.id, { reviewNote: noteCheck.value })
      : await api.rejectAdminOrganizationRequest(request.id, { reason: noteCheck.value });

    const queue = await loadOrganizationRequestsQueue({ statusFilter, api });
    return {
      ok: true,
      request: updatedRequest,
      requests: queue.requests,
      queueError: queue.error,
    };
  } catch (error) {
    const parsed = extractApiError(
      error,
      mode === "approve"
        ? "Unable to approve organization request."
        : "Unable to reject organization request.",
    );
    return { ok: false, errorMessage: parsed.message, status: parsed.status };
  }
}

export function submitApproveRequest({
  request,
  reviewNote = "",
  currentUser,
  statusFilter = "",
  api = defaultAdminApi,
}) {
  return executeRequestDecision({
    mode: "approve",
    request,
    noteText: reviewNote,
    currentUser,
    statusFilter,
    api,
  });
}

export function submitRejectRequest({
  request,
  reason = "",
  currentUser,
  statusFilter = "",
  api = defaultAdminApi,
}) {
  return executeRequestDecision({
    mode: "reject",
    request,
    noteText: reason,
    currentUser,
    statusFilter,
    api,
  });
}

export async function submitCreateOrganization({
  name,
  ownerEmail = "",
  api = defaultAdminApi,
  refreshUser,
}) {
  const validation = validateCreateOrganizationForm({ name, ownerEmail });
  if (!validation.valid) {
    return {
      ok: false,
      fieldErrors: validation.errors,
      errorMessage: validation.errors.name || validation.errors.ownerEmail || "Check the organization details.",
    };
  }

  try {
    const organization = await api.createPlatformOrganization(validation.payload);
    if (typeof refreshUser === "function") {
      try {
        await refreshUser();
      } catch {
        // Ignore non-fatal profile refresh errors after org creation succeeds.
      }
    }
    return { ok: true, organization };
  } catch (error) {
    const parsed = extractApiError(error, "Unable to create organization.");
    return {
      ok: false,
      fieldErrors: parsed.fieldErrors ?? {},
      errorMessage: parsed.message,
      status: parsed.status,
    };
  }
}

export async function inspectOrganizationStatus({
  rawOrganizationId,
  api = defaultAdminApi,
}) {
  const idCheck = parseOrganizationIdInput(rawOrganizationId);
  if (!idCheck.valid) {
    return { ok: false, statusData: null, errorMessage: idCheck.error };
  }

  try {
    const statusData = await api.getOrganizationGovernanceStatus(idCheck.organizationId);
    return { ok: true, statusData, errorMessage: "" };
  } catch (error) {
    const parsed = extractApiError(error, "Unable to inspect organization status.");
    return { ok: false, statusData: null, errorMessage: parsed.message, status: parsed.status };
  }
}

async function executeLifecycleTransition({
  action,
  orgStatus,
  api,
}) {
  const allowed = action === "suspend"
    ? canSuspendOrganization(orgStatus)
    : canReactivateOrganization(orgStatus);
  if (!allowed) {
    return {
      ok: false,
      errorMessage:
        action === "suspend"
          ? "Only active organizations can be suspended."
          : "Only suspended organizations can be reactivated.",
    };
  }

  try {
    const statusData = action === "suspend"
      ? await api.suspendPlatformOrganization(orgStatus.id)
      : await api.reactivatePlatformOrganization(orgStatus.id);
    return { ok: true, statusData };
  } catch (error) {
    const parsed = extractApiError(
      error,
      action === "suspend"
        ? "Unable to suspend organization."
        : "Unable to reactivate organization.",
    );
    return { ok: false, errorMessage: parsed.message, status: parsed.status };
  }
}

export function submitSuspendOrganization({ orgStatus, api = defaultAdminApi }) {
  return executeLifecycleTransition({ action: "suspend", orgStatus, api });
}

export function submitReactivateOrganization({ orgStatus, api = defaultAdminApi }) {
  return executeLifecycleTransition({ action: "reactivate", orgStatus, api });
}

export async function submitRecoverOwnership({
  orgStatus,
  newOwnerUserId,
  reason = "",
  api = defaultAdminApi,
}) {
  const eligibility = getOwnershipRecoveryEligibility(orgStatus);
  if (!eligibility.eligible) {
    return { ok: false, fieldErrors: {}, errorMessage: eligibility.reason };
  }

  const formCheck = validateOwnershipRecoveryForm({ newOwnerUserId, reason }, orgStatus);
  if (!formCheck.valid) {
    return {
      ok: false,
      fieldErrors: formCheck.errors,
      errorMessage: formCheck.errors.newOwnerUserId || formCheck.errors.reason || "Check recovery details.",
    };
  }

  try {
    const recovery = await api.recoverOrganizationOwnership(
      orgStatus.id,
      formCheck.payload,
    );
    try {
      const refreshedStatus = await api.getOrganizationGovernanceStatus(orgStatus.id);
      return { ok: true, recovery, statusData: refreshedStatus, refreshError: "" };
    } catch (refreshErr) {
      return {
        ok: true,
        recovery,
        statusData: orgStatus,
        refreshError: extractApiError(refreshErr, "Ownership recovered, but could not refresh organization status.").message,
      };
    }
  } catch (error) {
    const parsed = extractApiError(error, "Unable to recover organization ownership.");
    return {
      ok: false,
      fieldErrors: parsed.fieldErrors ?? {},
      errorMessage: parsed.message,
      status: parsed.status,
    };
  }
}
