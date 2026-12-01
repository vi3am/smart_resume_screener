/**
 * Organization membership, invitation, and governance domain helpers.
 *
 * All authorization checks mirror backend/app/routers/organizations.py and
 * backend/app/core/organization_access.py. Platform Admin status is strictly
 * excluded from organization-scoped permission resolution.
 */

const VALID_ORG_ROLES = new Set(["owner", "admin", "recruiter", "viewer"]);
const MEMBER_MANAGEMENT_ROLES = new Set(["owner", "admin"]);
const INVITABLE_BY_OWNER = ["admin", "recruiter", "viewer"];
const INVITABLE_BY_ADMIN = ["recruiter", "viewer"];
const LEAVE_ALLOWED_ROLES = new Set(["admin", "recruiter", "viewer"]);

const ROLE_ORDER = {
  owner: 0,
  admin: 1,
  recruiter: 2,
  viewer: 3,
};

const ROLE_LABELS = {
  owner: "Owner",
  admin: "Admin",
  recruiter: "Recruiter",
  viewer: "Viewer",
};

const ROLE_BADGE_VARIANTS = {
  owner: "brand",
  admin: "info",
  recruiter: "success",
  viewer: "neutral",
};

const ROLE_DESCRIPTIONS = {
  owner: "Full workspace access including admin management and ownership transfer.",
  admin: "Manage recruiters, viewers, invitations, and delete empty job postings.",
  recruiter: "Create and manage job postings, resumes, and AI screening runs.",
  viewer: "Read-only access to jobs, candidates, and screening results.",
};

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

const DATE_FORMATTER = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
});

const DATETIME_FORMATTER = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

export function normalizeOrganizationRole(role) {
  if (typeof role !== "string") return null;
  const normalized = role.trim().toLowerCase();
  return VALID_ORG_ROLES.has(normalized) ? normalized : null;
}

function isContextSuspended(orgContext) {
  if (!orgContext || typeof orgContext !== "object") return true;
  if (orgContext.activeOrganization === null) return true;
  if (orgContext.isActiveOrgSuspended) return true;
  if (orgContext.activeOrganization?.is_active === false) return true;
  if (
    typeof orgContext.activeOrganization?.status === "string"
    && orgContext.activeOrganization.status.trim().toLowerCase() === "suspended"
  ) {
    return true;
  }
  return false;
}

function resolveActorRole(orgContext) {
  if (isContextSuspended(orgContext)) return null;
  // Strictly resolve organization role; never escalate from isPlatformAdmin.
  const candidate = orgContext.activeRole ?? orgContext.activeOrganization?.role ?? null;
  return normalizeOrganizationRole(candidate);
}

export function canManageMembers(orgContext) {
  const actorRole = resolveActorRole(orgContext);
  return actorRole !== null && MEMBER_MANAGEMENT_ROLES.has(actorRole);
}

export function canViewInvitations(orgContext) {
  return canManageMembers(orgContext);
}

export function getInvitableRoles(orgContext) {
  const actorRole = resolveActorRole(orgContext);
  if (actorRole === "owner") return [...INVITABLE_BY_OWNER];
  if (actorRole === "admin") return [...INVITABLE_BY_ADMIN];
  return [];
}

export function canRevokeInvitation(orgContext, invitation) {
  const actorRole = resolveActorRole(orgContext);
  if (!actorRole || !MEMBER_MANAGEMENT_ROLES.has(actorRole)) return false;
  if (!invitation || typeof invitation !== "object") return false;
  if (typeof invitation.id !== "string" || !invitation.id.trim()) return false;

  if (typeof invitation.status === "string" && invitation.status.trim().toLowerCase() !== "pending") {
    return false;
  }

  const inviteRole = normalizeOrganizationRole(invitation.role);
  if (!inviteRole || inviteRole === "owner") return false;
  if (actorRole === "admin" && inviteRole === "admin") return false;
  return true;
}

export function getAssignableRolesForMember(orgContext, member) {
  const actorRole = resolveActorRole(orgContext);
  if (!actorRole || !MEMBER_MANAGEMENT_ROLES.has(actorRole)) return [];
  if (!member || typeof member !== "object" || member.is_self === true) return [];

  const targetRole = normalizeOrganizationRole(member.role);
  if (!targetRole || targetRole === "owner") return [];

  if (actorRole === "owner") {
    return [...INVITABLE_BY_OWNER];
  }
  if (actorRole === "admin") {
    if (targetRole === "admin") return [];
    return [...INVITABLE_BY_ADMIN];
  }
  return [];
}

export function canChangeMemberRole(orgContext, member) {
  return getAssignableRolesForMember(orgContext, member).length > 0;
}

export function canRemoveMember(orgContext, member) {
  const actorRole = resolveActorRole(orgContext);
  if (!actorRole || !MEMBER_MANAGEMENT_ROLES.has(actorRole)) return false;
  if (!member || typeof member !== "object" || member.is_self === true) return false;

  const targetRole = normalizeOrganizationRole(member.role);
  if (!targetRole || targetRole === "owner") return false;
  if (actorRole === "admin" && targetRole === "admin") return false;
  return true;
}

export function canTransferOwnership(orgContext) {
  return resolveActorRole(orgContext) === "owner";
}

export function getEligibleOwnershipTransferTargets(members, orgContext) {
  if (!canTransferOwnership(orgContext) || !Array.isArray(members)) return [];
  return members.filter((member) => {
    if (!member || typeof member !== "object") return false;
    if (member.is_self === true) return false;
    if (normalizeOrganizationRole(member.role) === "owner") return false;
    return Number.isInteger(member.user_id) && member.user_id > 0;
  });
}

export function canLeaveOrganization(orgContext) {
  const actorRole = resolveActorRole(orgContext);
  return actorRole !== null && LEAVE_ALLOWED_ROLES.has(actorRole);
}

export function canUpdateOrganization(orgContext) {
  return resolveActorRole(orgContext) === "owner";
}

export function canDeleteOrganization(orgContext) {
  return resolveActorRole(orgContext) === "owner";
}

export function validateOrganizationName(rawName, currentName = "") {
  const value = typeof rawName === "string" ? rawName.trim() : "";
  if (!value) {
    return {
      valid: false,
      value: "",
      error: "Enter an organization name.",
    };
  }
  if (value.length > 160) {
    return {
      valid: false,
      value,
      error: "Organization name must be 160 characters or fewer.",
    };
  }
  const existing = typeof currentName === "string" ? currentName.trim() : "";
  if (existing && value === existing) {
    return {
      valid: false,
      value,
      error: "Enter a different organization name.",
    };
  }
  return {
    valid: true,
    value,
    error: "",
  };
}

export function validateInviteForm(values, orgContext) {
  const input = values ?? {};
  const allowedRoles = getInvitableRoles(orgContext);
  const errors = {};

  const email = typeof input.email === "string" ? input.email.trim().toLowerCase() : "";
  if (!email) {
    errors.email = "Enter the invitee's email address.";
  } else if (!EMAIL_PATTERN.test(email)) {
    errors.email = "Enter a valid email address.";
  }

  const role = normalizeOrganizationRole(input.role);
  if (!role || !allowedRoles.includes(role)) {
    errors.role = allowedRoles.length > 0
      ? "Select a permitted invitation role."
      : "Your role does not permit creating invitations.";
  }

  const valid = Object.keys(errors).length === 0;
  return {
    valid,
    errors,
    payload: valid ? { email, role } : null,
  };
}

export function buildInvitationAcceptLink(token, origin) {
  if (typeof token !== "string" || typeof origin !== "string") return "";
  const cleanToken = token.trim();
  const cleanOrigin = origin.trim().replace(/\/+$/, "");
  if (!cleanToken || !cleanOrigin) return "";
  if (!/^https?:\/\/[^/\s]+$/i.test(cleanOrigin)) return "";
  return `${cleanOrigin}/invitations/${encodeURIComponent(cleanToken)}`;
}

export function sortOrganizationMembers(members) {
  if (!Array.isArray(members)) return [];
  return [...members].sort((a, b) => {
    const rankA = ROLE_ORDER[normalizeOrganizationRole(a?.role)] ?? 99;
    const rankB = ROLE_ORDER[normalizeOrganizationRole(b?.role)] ?? 99;
    if (rankA !== rankB) return rankA - rankB;
    return (Number(a?.id) || 0) - (Number(b?.id) || 0);
  });
}

export function formatOrganizationDate(isoValue) {
  if (!isoValue) return "Not specified";
  const parsed = new Date(isoValue);
  if (Number.isNaN(parsed.getTime())) return "Not specified";
  return DATE_FORMATTER.format(parsed);
}

export function formatOrganizationDateTime(isoValue) {
  if (!isoValue) return "Not specified";
  const parsed = new Date(isoValue);
  if (Number.isNaN(parsed.getTime())) return "Not specified";
  return DATETIME_FORMATTER.format(parsed);
}

export function getRoleLabel(role) {
  const normalized = normalizeOrganizationRole(role);
  return normalized ? ROLE_LABELS[normalized] : "Member";
}

export function getRoleBadgeVariant(role) {
  const normalized = normalizeOrganizationRole(role);
  return normalized ? ROLE_BADGE_VARIANTS[normalized] : "neutral";
}

export function getRoleDescription(role) {
  const normalized = normalizeOrganizationRole(role);
  return normalized ? ROLE_DESCRIPTIONS[normalized] : "";
}

export function resolvePostLeaveDestination(remainingOrganizations) {
  return Array.isArray(remainingOrganizations) && remainingOrganizations.length > 0
    ? "/select-organization"
    : "/onboarding";
}
