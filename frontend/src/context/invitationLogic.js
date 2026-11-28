import { extractApiError } from "../api/errorMessage.js";

export const INVITATION_TOKEN_MIN_LENGTH = 32;
export const INVITATION_TOKEN_MAX_LENGTH = 128;

export function normalizeInvitationToken(rawToken) {
  return typeof rawToken === "string" ? rawToken.trim() : "";
}

/**
 * Validates an invitation token against backend InvitePreviewRequest / InviteAccept
 * constraints without ever echoing the raw token into user-facing error text.
 */
export function validateInvitationToken(rawToken) {
  const token = normalizeInvitationToken(rawToken);
  if (!token) {
    return {
      valid: false,
      token: "",
      error: "Enter or paste your invitation token to continue.",
    };
  }
  if (
    token.length < INVITATION_TOKEN_MIN_LENGTH
    || token.length > INVITATION_TOKEN_MAX_LENGTH
    || /\s/.test(token)
  ) {
    return {
      valid: false,
      token: "",
      error:
        "This invitation link or token does not look valid. Check that you copied the full invitation token and try again.",
    };
  }
  return { valid: true, token, error: "" };
}

export function classifyInvitationError(error) {
  const parsed = extractApiError(
    error,
    "Unable to process this invitation right now. Please try again.",
  );
  const detailLower = parsed.message.toLowerCase();

  if (parsed.isNetworkError) {
    return {
      code: "NETWORK_ERROR",
      message: parsed.message,
    };
  }

  if (parsed.status === 401) {
    return {
      code: "AUTH_REQUIRED",
      message: "Sign in with the invited email address to review and accept this invitation.",
    };
  }

  if (parsed.status === 403) {
    if (detailLower.includes("verify your email")) {
      return {
        code: "EMAIL_UNVERIFIED",
        message:
          "Verify your email address before accepting this organization invitation.",
      };
    }
    return {
      code: "EMAIL_MISMATCH",
      message:
        "This invitation was sent to a different email address. Sign out and sign in with the email address that received the invitation.",
    };
  }

  if (parsed.status === 409) {
    if (detailLower.includes("suspended")) {
      return {
        code: "ORGANIZATION_SUSPENDED",
        message:
          "This organization is currently suspended and cannot accept new members right now. Contact the organization administrator for help.",
      };
    }
    if (detailLower.includes("already a member")) {
      return {
        code: "ALREADY_MEMBER",
        message:
          "Your account is already a member of this organization. Open your organizations list to switch into it.",
      };
    }
    if (detailLower.includes("already been accepted")) {
      return {
        code: "ALREADY_ACCEPTED",
        message:
          "This invitation has already been accepted. Open your organizations list to access the workspace.",
      };
    }
  }

  if (parsed.status === 400 || parsed.status === 422) {
    return {
      code: "INVALID_OR_UNAVAILABLE",
      message:
        "This invitation is invalid, expired, revoked, or has already been used. Ask an organization administrator for a new invitation.",
    };
  }

  return {
    code: "UNKNOWN",
    message: parsed.message,
  };
}

/**
 * After accepting an invitation and refreshing authoritative /auth/me memberships,
 * route to explicit organization selection (never auto-selecting organizations[0]).
 */
export function resolvePostInvitationDestination(memberships) {
  if (Array.isArray(memberships) && memberships.length > 0) {
    return "/select-organization";
  }
  return "/onboarding";
}
