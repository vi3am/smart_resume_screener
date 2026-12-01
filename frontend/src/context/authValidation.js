import { resolveSelectedOrganization } from "./organizationUtils.js";

export function utf8ByteLength(value) {
  return new TextEncoder().encode(String(value ?? "")).length;
}

export function validateLoginFields({ email, password }) {
  const trimmedEmail = typeof email === "string" ? email.trim() : "";
  const rawPassword = typeof password === "string" ? password : "";
  const fieldErrors = {};

  if (!trimmedEmail) {
    fieldErrors.email = "Enter your email address.";
  }
  if (!rawPassword) {
    fieldErrors.password = "Enter your password.";
  }

  const keys = Object.keys(fieldErrors);
  if (keys.length === 0) {
    return { valid: true, fieldErrors: {}, summaryMessage: "" };
  }

  return {
    valid: false,
    fieldErrors,
    summaryMessage:
      keys.length > 1
        ? "Enter both your email address and password."
        : fieldErrors[keys[0]],
  };
}

export function validateRegistrationFields({ email, password, confirmPassword }) {
  const trimmedEmail = typeof email === "string" ? email.trim() : "";
  const rawPassword = typeof password === "string" ? password : "";
  const rawConfirm = typeof confirmPassword === "string" ? confirmPassword : "";
  const fieldErrors = {};

  if (!trimmedEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
    fieldErrors.email = "Enter a valid email address.";
  }

  if (rawPassword.length < 8) {
    fieldErrors.password = "Password must be at least 8 characters.";
  } else if (utf8ByteLength(rawPassword) > 72) {
    fieldErrors.password =
      "Password is too long. Shorten it to 72 characters or fewer.";
  }

  if (!rawConfirm) {
    fieldErrors.confirmPassword = "Confirm your password.";
  } else if (rawPassword !== rawConfirm) {
    fieldErrors.confirmPassword = "Passwords do not match.";
  }

  const keys = Object.keys(fieldErrors);
  if (keys.length === 0) {
    return { valid: true, fieldErrors: {}, summaryMessage: "" };
  }

  return {
    valid: false,
    fieldErrors,
    summaryMessage:
      keys.length > 1
        ? "Review the highlighted fields before continuing."
        : fieldErrors[keys[0]],
  };
}

export function validateEmailOnly({ email }) {
  const trimmedEmail = typeof email === "string" ? email.trim() : "";
  if (!trimmedEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
    return {
      valid: false,
      fieldErrors: { email: "Enter a valid email address." },
      summaryMessage: "Enter a valid email address.",
    };
  }
  return { valid: true, fieldErrors: {}, summaryMessage: "" };
}

export function validateOtpCode(code) {
  const cleaned = typeof code === "string" ? code.replace(/\s+/g, "") : "";
  if (!/^\d{6}$/.test(cleaned)) {
    return {
      valid: false,
      cleanedCode: cleaned,
      errorMessage: "Enter the 6-digit verification code from your email.",
    };
  }
  return { valid: true, cleanedCode: cleaned, errorMessage: "" };
}

/**
 * Validates an internal redirect location, rejecting external URLs,
 * protocol-relative URLs, non-path schemes, and auth page loops.
 */
export function resolveSafeRedirectPath(fromLocation) {
  const pathname = fromLocation?.pathname;
  if (typeof pathname !== "string") return null;

  const trimmed = pathname.trim();
  if (!trimmed.startsWith("/") || trimmed.startsWith("//") || trimmed.includes("\\")) {
    return null;
  }
  if (trimmed === "/login" || trimmed === "/register" || trimmed === "/forgot-password") {
    return null;
  }

  const search = typeof fromLocation?.search === "string" ? fromLocation.search : "";
  if (search && !search.startsWith("?")) {
    return trimmed;
  }

  return `${trimmed}${search}`;
}

/**
 * Determines where to send an authenticated user based on authoritative /auth/me
 * profile data while strictly enforcing the no-auto-select organization rule.
 */
export function resolvePostAuthDestination(profile, fromLocation, savedOrgId) {
  const safeRedirect = resolveSafeRedirectPath(fromLocation);
  if (safeRedirect) {
    return safeRedirect;
  }

  const memberships = Array.isArray(profile?.organizations) ? profile.organizations : [];
  const matchedOrg = resolveSelectedOrganization(memberships, savedOrgId);
  if (matchedOrg) return "/workspace";
  if (memberships.length > 0) return "/select-organization";
  return "/onboarding";
}

/**
 * Prevents auth pages (/login, /register) from firing an automatic <Navigate>
 * while an active form submission is completing its own navigate(dest, { state })
 * transition, preserving one-time route state such as registrationSuccess.
 */
export function shouldRedirectAuthenticatedAuthRoute({ isAuthenticated, submitting }) {
  return Boolean(isAuthenticated && !submitting);
}

export function buildPostRegisterNavigationState({ pendingInvitationToken }) {
  if (pendingInvitationToken) {
    return {
      invitationToken: pendingInvitationToken,
      registrationSuccess: true,
    };
  }
  return { registrationSuccess: true };
}

/**
 * Reads and strips a one-time boolean flag from React Router location.state so
 * replacing history state prevents browser reloads or revisits from repeating
 * one-time feedback banners.
 */
export function consumeOneTimeLocationFlag(locationState, flagKey) {
  if (!locationState || typeof locationState !== "object" || !locationState[flagKey]) {
    return { consumed: false, nextState: locationState ?? null };
  }

  const remaining = { ...locationState };
  delete remaining[flagKey];
  return {
    consumed: true,
    nextState: Object.keys(remaining).length > 0 ? remaining : null,
  };
}

function validatePasswordAndConfirm(newPassword, confirmPassword, fieldErrors) {
  const rawNew = typeof newPassword === "string" ? newPassword : "";
  const rawConfirm = typeof confirmPassword === "string" ? confirmPassword : "";

  if (rawNew.length < 8) {
    fieldErrors.newPassword = "New password must be at least 8 characters.";
  } else if (utf8ByteLength(rawNew) > 72) {
    fieldErrors.newPassword =
      "New password is too long. Shorten it to 72 characters or fewer.";
  }

  if (!rawConfirm) {
    fieldErrors.confirmPassword = "Confirm your new password.";
  } else if (rawNew !== rawConfirm) {
    fieldErrors.confirmPassword = "Passwords do not match.";
  }
}

export function validatePasswordChangeFields({
  currentPassword,
  newPassword,
  confirmPassword,
}) {
  const rawCurrent = typeof currentPassword === "string" ? currentPassword : "";
  const rawNew = typeof newPassword === "string" ? newPassword : "";
  const fieldErrors = {};

  if (!rawCurrent) {
    fieldErrors.currentPassword = "Enter your current password.";
  }

  validatePasswordAndConfirm(rawNew, confirmPassword, fieldErrors);

  if (!fieldErrors.newPassword && rawCurrent && rawNew === rawCurrent) {
    fieldErrors.newPassword = "New password must be different from your current password.";
  }

  const keys = Object.keys(fieldErrors);
  if (keys.length === 0) {
    return { valid: true, fieldErrors: {}, summaryMessage: "" };
  }

  return {
    valid: false,
    fieldErrors,
    summaryMessage:
      keys.length > 1
        ? "Review the highlighted password fields before continuing."
        : fieldErrors[keys[0]],
  };
}

export function validateNewPasswordFields({ newPassword, confirmPassword }) {
  const fieldErrors = {};
  validatePasswordAndConfirm(newPassword, confirmPassword, fieldErrors);

  const keys = Object.keys(fieldErrors);
  if (keys.length === 0) {
    return { valid: true, fieldErrors: {}, summaryMessage: "" };
  }

  return {
    valid: false,
    fieldErrors,
    summaryMessage:
      keys.length > 1
        ? "Review the highlighted password fields before continuing."
        : fieldErrors[keys[0]],
  };
}

export function validatePasswordResetFields({ code, newPassword, confirmPassword }) {
  const fieldErrors = {};
  const otpCheck = validateOtpCode(code);
  if (!otpCheck.valid) {
    fieldErrors.code = otpCheck.errorMessage;
  }

  validatePasswordAndConfirm(newPassword, confirmPassword, fieldErrors);

  const keys = Object.keys(fieldErrors);
  if (keys.length === 0) {
    return {
      valid: true,
      cleanedCode: otpCheck.cleanedCode,
      fieldErrors: {},
      summaryMessage: "",
    };
  }

  return {
    valid: false,
    cleanedCode: otpCheck.cleanedCode,
    fieldErrors,
    summaryMessage:
      keys.length > 1
        ? "Review the highlighted fields before resetting your password."
        : fieldErrors[keys[0]],
  };
}
