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
