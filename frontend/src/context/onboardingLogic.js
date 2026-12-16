import { extractApiError } from "../api/errorMessage.js";
import { normalizeOrgId } from "./organizationUtils.js";

export const ORG_NAME_MAX_LENGTH = 160;
export const ORG_JUSTIFICATION_MAX_LENGTH = 1000;

const STATUS_META = {
  pending: { label: "Pending review", variant: "warning" },
  approved: { label: "Approved", variant: "success" },
  rejected: { label: "Rejected", variant: "danger" },
  cancelled: { label: "Cancelled", variant: "neutral" },
};

export function validateOrganizationRequestFields({ organizationName, justification }) {
  const cleanedName = typeof organizationName === "string" ? organizationName.trim() : "";
  const cleanedJustification =
    typeof justification === "string" ? justification.trim() : "";
  const fieldErrors = {};

  if (!cleanedName) {
    fieldErrors.organization_name = "Enter the name of the organization you want to create.";
  } else if (cleanedName.length > ORG_NAME_MAX_LENGTH) {
    fieldErrors.organization_name = `Organization name must be ${ORG_NAME_MAX_LENGTH} characters or fewer.`;
  }

  if (cleanedJustification.length > ORG_JUSTIFICATION_MAX_LENGTH) {
    fieldErrors.justification = `Justification must be ${ORG_JUSTIFICATION_MAX_LENGTH} characters or fewer.`;
  }

  if (Object.keys(fieldErrors).length > 0) {
    return {
      valid: false,
      fieldErrors,
      summaryMessage:
        Object.keys(fieldErrors).length > 1
          ? "Review the highlighted fields before submitting your request."
          : Object.values(fieldErrors)[0],
      payload: null,
    };
  }

  const payload = { organization_name: cleanedName };
  if (cleanedJustification) {
    payload.justification = cleanedJustification;
  }

  return {
    valid: true,
    fieldErrors: {},
    summaryMessage: "",
    payload,
  };
}

export function hasPendingOrganizationRequest(requests) {
  if (!Array.isArray(requests)) return false;
  return requests.some((req) => req?.status === "pending");
}

export function classifyOrganizationRequestError(error) {
  const parsed = extractApiError(
    error,
    "Unable to submit your organization request right now. Please try again.",
  );
  const lowerDetail = parsed.message.toLowerCase();
  const isDuplicatePending =
    parsed.status === 409 && lowerDetail.includes("pending");

  if (isDuplicatePending) {
    return {
      ...parsed,
      isDuplicatePending: true,
      message:
        "You already have a pending organization request. Wait for review or cancel your current request before submitting a new one.",
    };
  }

  return {
    ...parsed,
    isDuplicatePending: false,
  };
}

export function formatOrganizationRequestStatus(status) {
  return STATUS_META[status] ?? { label: "Unknown", variant: "neutral" };
}

export function shouldPromptMembershipRefresh(requests, memberships) {
  if (!Array.isArray(requests) || requests.length === 0) return false;
  const knownOrgIds = new Set(
    (Array.isArray(memberships) ? memberships : [])
      .map((org) => normalizeOrgId(org?.id))
      .filter(Boolean),
  );

  return requests.some((req) => {
    if (req?.status !== "approved") return false;
    const reqOrgId = normalizeOrgId(req?.organization_id);
    return reqOrgId !== null && !knownOrgIds.has(reqOrgId);
  });
}

export function validateCreateOrganizationFields({ name }) {
  const cleanedName = typeof name === "string" ? name.trim() : "";
  const fieldErrors = {};

  if (!cleanedName) {
    fieldErrors.name = "Enter the name of the organization you want to create.";
  } else if (cleanedName.length > ORG_NAME_MAX_LENGTH) {
    fieldErrors.name = `Organization name must be ${ORG_NAME_MAX_LENGTH} characters or fewer.`;
  }

  if (Object.keys(fieldErrors).length > 0) {
    return {
      valid: false,
      fieldErrors,
      summaryMessage: Object.values(fieldErrors)[0],
      payload: null,
    };
  }

  return {
    valid: true,
    fieldErrors: {},
    summaryMessage: "",
    payload: { name: cleanedName },
  };
}

export function classifyCreateOrganizationError(error) {
  const parsed = extractApiError(
    error,
    "Unable to create your organization right now. Please try again.",
  );
  const lowerDetail = parsed.message.toLowerCase();
  const isLimitReached = parsed.status === 403 && lowerDetail.includes("limit");

  return {
    ...parsed,
    isLimitReached,
  };
}

export function deriveOrganizationQuotaSummary(quota, organizations, isPlatformAdmin = false) {
  if (quota && typeof quota === "object") {
    const ownedCount = Number.isFinite(quota.owned_count) ? quota.owned_count : 0;
    const maxOwned = Number.isFinite(quota.max_owned) ? quota.max_owned : 1;
    const isExempt = Boolean(quota.is_exempt);
    const remaining = isExempt
      ? null
      : (Number.isFinite(quota.remaining) ? quota.remaining : Math.max(0, maxOwned - ownedCount));
    const canCreate = typeof quota.can_create === "boolean"
      ? quota.can_create
      : (isExempt || ownedCount < maxOwned);

    return {
      ownedCount,
      maxOwned,
      remaining,
      isExempt,
      canCreate,
      loaded: true,
    };
  }

  const ownedCount = Array.isArray(organizations)
    ? organizations.filter((org) => org?.role === "owner").length
    : 0;
  const maxOwned = 1;
  const isExempt = isPlatformAdmin === true;

  return {
    ownedCount,
    maxOwned,
    remaining: isExempt ? null : Math.max(0, maxOwned - ownedCount),
    isExempt,
    canCreate: isExempt || ownedCount < maxOwned,
    loaded: false,
  };
}
