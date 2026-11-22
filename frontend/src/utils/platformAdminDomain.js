/**
 * Platform Admin governance & organization-request domain helpers.
 *
 * Mirrors authorization and state-transition rules in:
 * - backend/app/core/deps.py (require_platform_admin)
 * - backend/app/services/organization_requests.py
 * - backend/app/services/organization_lifecycle.py
 */

export const ORG_NAME_MAX_LENGTH = 160;
export const NOTE_MAX_LENGTH = 500;

export const REQUEST_STATUS_FILTERS = [
  { value: "", label: "All requests" },
  { value: "pending", label: "Pending" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" },
  { value: "cancelled", label: "Cancelled" },
];

const REQUEST_STATUS_META = {
  pending: {
    value: "pending",
    label: "Pending",
    variant: "warning",
    isPending: true,
    isTerminal: false,
  },
  approved: {
    value: "approved",
    label: "Approved",
    variant: "success",
    isPending: false,
    isTerminal: true,
  },
  rejected: {
    value: "rejected",
    label: "Rejected",
    variant: "danger",
    isPending: false,
    isTerminal: true,
  },
  cancelled: {
    value: "cancelled",
    label: "Cancelled",
    variant: "neutral",
    isPending: false,
    isTerminal: true,
  },
};

const ORGANIZATION_STATUS_META = {
  active: {
    value: "active",
    label: "Active",
    variant: "success",
    isActive: true,
    isSuspended: false,
  },
  suspended: {
    value: "suspended",
    label: "Suspended",
    variant: "warning",
    isActive: false,
    isSuspended: true,
  },
};

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function canAccessPlatformAdmin(user) {
  return Boolean(
    user
    && typeof user === "object"
    && user.is_active === true
    && user.is_platform_admin === true,
  );
}

export function getRequestStatusMeta(rawStatus) {
  if (typeof rawStatus !== "string" || !rawStatus.trim()) {
    return {
      value: "unknown",
      label: "Unknown",
      variant: "neutral",
      isPending: false,
      isTerminal: false,
    };
  }
  const clean = rawStatus.trim().toLowerCase();
  if (REQUEST_STATUS_META[clean]) {
    return REQUEST_STATUS_META[clean];
  }
  // Future or unexpected status values fail closed and are never treated as pending.
  return {
    value: clean,
    label: rawStatus.trim(),
    variant: "neutral",
    isPending: false,
    isTerminal: false,
  };
}

export function canReviewOrganizationRequest(request, currentUser) {
  if (!canAccessPlatformAdmin(currentUser)) {
    return {
      allowed: false,
      reason: "Platform administrator privileges are required.",
    };
  }
  if (!request || typeof request !== "object") {
    return {
      allowed: false,
      reason: "Select an organization request to review.",
    };
  }
  const statusMeta = getRequestStatusMeta(request.status);
  if (!statusMeta.isPending) {
    return {
      allowed: false,
      reason: `Only pending requests can be reviewed (current status: ${statusMeta.label}).`,
    };
  }
  if (Number(request.requested_by) === Number(currentUser.id)) {
    return {
      allowed: false,
      reason: "Platform administrators cannot review their own organization request.",
    };
  }
  return { allowed: true, reason: "" };
}

export function validateReviewNoteInput(rawText, { label = "Note", maxLength = NOTE_MAX_LENGTH } = {}) {
  if (rawText === null || rawText === undefined) {
    return { valid: true, error: "", value: null };
  }
  if (typeof rawText !== "string") {
    return { valid: false, error: `${label} must be text.`, value: null };
  }
  const trimmed = rawText.trim();
  if (!trimmed) {
    return { valid: true, error: "", value: null };
  }
  if (trimmed.length > maxLength) {
    return {
      valid: false,
      error: `${label} must be ${maxLength} characters or fewer.`,
      value: null,
    };
  }
  return { valid: true, error: "", value: trimmed };
}

export function validateCreateOrganizationForm({ name, ownerEmail } = {}) {
  const errors = {};
  const cleanName = typeof name === "string" ? name.trim() : "";
  if (!cleanName) {
    errors.name = "Enter an organization name.";
  } else if (cleanName.length > ORG_NAME_MAX_LENGTH) {
    errors.name = `Organization name must be ${ORG_NAME_MAX_LENGTH} characters or fewer.`;
  }

  let normalizedEmail = null;
  if (typeof ownerEmail === "string" && ownerEmail.trim()) {
    normalizedEmail = ownerEmail.trim().toLowerCase();
    if (!EMAIL_PATTERN.test(normalizedEmail)) {
      errors.ownerEmail = "Enter a valid initial owner email address, or leave blank.";
    }
  }

  const valid = Object.keys(errors).length === 0;
  return {
    valid,
    errors,
    payload: valid ? { name: cleanName, ownerEmail: normalizedEmail } : null,
  };
}

export function parseOrganizationIdInput(rawValue) {
  if (rawValue === null || rawValue === undefined) {
    return {
      valid: false,
      organizationId: null,
      error: "Enter a positive numeric organization ID.",
    };
  }
  const trimmed = String(rawValue).trim();
  if (!/^\d+$/.test(trimmed) || Number(trimmed) <= 0) {
    return {
      valid: false,
      organizationId: null,
      error: "Enter a valid positive integer organization ID.",
    };
  }
  return {
    valid: true,
    organizationId: Number(trimmed),
    error: "",
  };
}

export function getOrganizationStatusMeta(rawStatus) {
  if (typeof rawStatus !== "string" || !rawStatus.trim()) {
    return {
      value: "unknown",
      label: "Unknown",
      variant: "neutral",
      isActive: false,
      isSuspended: false,
    };
  }
  const clean = rawStatus.trim().toLowerCase();
  if (ORGANIZATION_STATUS_META[clean]) {
    return ORGANIZATION_STATUS_META[clean];
  }
  return {
    value: clean,
    label: rawStatus.trim(),
    variant: "neutral",
    isActive: false,
    isSuspended: false,
  };
}

export function canSuspendOrganization(orgStatus) {
  return getOrganizationStatusMeta(orgStatus?.status).isActive;
}

export function canReactivateOrganization(orgStatus) {
  return getOrganizationStatusMeta(orgStatus?.status).isSuspended;
}

export function getOwnershipRecoveryEligibility(orgStatus) {
  if (!orgStatus || typeof orgStatus !== "object") {
    return {
      eligible: false,
      reason: "Inspect an organization by ID before checking ownership recovery eligibility.",
    };
  }
  if (orgStatus.current_owner_user_id === null || orgStatus.current_owner_user_id === undefined) {
    return {
      eligible: false,
      reason: "This organization has no current owner membership to recover.",
    };
  }
  if (orgStatus.current_owner_is_active !== false) {
    return {
      eligible: false,
      reason: "Current organization owner is active; standard organization ownership transfer must be used instead.",
    };
  }
  return { eligible: true, reason: "" };
}

export function validateOwnershipRecoveryForm({ newOwnerUserId, reason } = {}, orgStatus) {
  const errors = {};
  const idCheck = parseOrganizationIdInput(newOwnerUserId);
  if (!idCheck.valid) {
    errors.newOwnerUserId = "Enter a valid positive integer user ID for the replacement owner.";
  } else if (
    orgStatus?.current_owner_user_id != null
    && idCheck.organizationId === Number(orgStatus.current_owner_user_id)
  ) {
    errors.newOwnerUserId = "Target user is already the current owner of this organization.";
  }

  const reasonCheck = validateReviewNoteInput(reason, {
    label: "Recovery reason",
    maxLength: NOTE_MAX_LENGTH,
  });
  if (!reasonCheck.valid) {
    errors.reason = reasonCheck.error;
  }

  const valid = Object.keys(errors).length === 0;
  return {
    valid,
    errors,
    payload: valid
      ? {
          newOwnerUserId: idCheck.organizationId,
          reason: reasonCheck.value,
        }
      : null,
  };
}
