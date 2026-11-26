/**
 * Role-specific UI experience profiles, mode resolvers, and capability metadata.
 *
 * Strictly mirrors backend RBAC boundaries:
 * - Organization roles: owner, admin, recruiter, viewer (organization_access.py)
 * - Platform Admin: is_platform_admin === true (deps.py) — strictly excluded from org elevation
 * - Zero-Org Onboarding: authenticated user without an active organization context
 */

const ORG_ROLE_KEYS = new Set(["owner", "admin", "recruiter", "viewer"]);

export const ROLE_EXPERIENCE_PROFILES = {
  owner: {
    key: "owner",
    label: "Owner",
    shortLabel: "Owner",
    tagline: "Full workspace & ownership control",
    summary: "Full hiring, team, and ownership governance.",
    iconName: "award",
    pillClass: "bg-role-owner-bg text-role-owner-text border-role-owner-border",
    softPillClass: "bg-role-owner-soft text-role-owner-soft-text border-role-owner-border/50",
    dotClass: "bg-role-owner-dot",
    accentBorderClass: "border-role-owner-border/60",
    softSurfaceClass: "bg-role-owner-soft/75 border-role-owner-border/45",
    capabilities: {
      allowed: [
        "Manage & delete empty jobs",
        "Upload resumes & run scoring",
        "Manage Admins, Recruiters & Viewers",
        "Transfer workspace ownership",
      ],
      restricted: [
        "Transfer ownership before leaving",
      ],
    },
    nav: {
      sectionLabel: "Owner",
      dashboardLabel: "Dashboard",
      jobsLabel: "Jobs",
      jobsBadge: "AI",
      teamLabel: "Team",
    },
  },
  admin: {
    key: "admin",
    label: "Admin",
    shortLabel: "Admin",
    tagline: "Operations & team management",
    summary: "Manage jobs, scoring, and Recruiter/Viewer access.",
    iconName: "shield",
    pillClass: "bg-role-admin-bg text-role-admin-text border-role-admin-border",
    softPillClass: "bg-role-admin-bg text-role-admin-text border-role-admin-border",
    dotClass: "bg-role-admin-dot",
    accentBorderClass: "border-role-admin-border",
    softSurfaceClass: "bg-role-admin-bg/65 border-role-admin-border",
    capabilities: {
      allowed: [
        "Manage & delete empty jobs",
        "Upload resumes & run scoring",
        "Manage Recruiters & Viewers",
        "Leave organization",
      ],
      restricted: [
        "Cannot manage Owner or Admins",
        "Cannot transfer ownership",
      ],
    },
    nav: {
      sectionLabel: "Admin",
      dashboardLabel: "Dashboard",
      jobsLabel: "Jobs",
      jobsBadge: "AI",
      teamLabel: "Team",
    },
  },
  recruiter: {
    key: "recruiter",
    label: "Recruiter",
    shortLabel: "Recruiter",
    tagline: "Candidate screening workbench",
    summary: "Author jobs, upload resumes, and run AI scoring.",
    iconName: "briefcase",
    pillClass: "bg-role-recruiter-bg text-role-recruiter-text border-role-recruiter-border",
    softPillClass: "bg-role-recruiter-bg text-role-recruiter-text border-role-recruiter-border",
    dotClass: "bg-role-recruiter-dot",
    accentBorderClass: "border-role-recruiter-border",
    softSurfaceClass: "bg-role-recruiter-bg/65 border-role-recruiter-border",
    capabilities: {
      allowed: [
        "Create, edit & archive jobs",
        "Upload resumes & review skills",
        "Run scoring & export CSV",
        "View directory & leave org",
      ],
      restricted: [
        "Cannot delete jobs",
        "Cannot manage members or invites",
      ],
    },
    nav: {
      sectionLabel: "Hiring",
      dashboardLabel: "Dashboard",
      jobsLabel: "Jobs",
      jobsBadge: "AI",
      teamLabel: "Directory",
    },
  },
  viewer: {
    key: "viewer",
    label: "Viewer",
    shortLabel: "Viewer",
    tagline: "Read-only candidate review",
    summary: "Inspect jobs, candidate rankings, and export CSV.",
    iconName: "eye",
    pillClass: "bg-role-viewer-bg text-role-viewer-text border-role-viewer-border",
    softPillClass: "bg-role-viewer-bg text-role-viewer-text border-role-viewer-border",
    dotClass: "bg-role-viewer-dot",
    accentBorderClass: "border-role-viewer-border",
    softSurfaceClass: "bg-role-viewer-bg/70 border-role-viewer-border",
    capabilities: {
      allowed: [
        "View jobs & resume profiles",
        "Inspect AI score breakdowns",
        "Export shortlisted CSV",
        "View directory & leave org",
      ],
      restricted: [
        "Cannot modify jobs or resumes",
        "Cannot run scoring",
        "Cannot manage members",
      ],
    },
    nav: {
      sectionLabel: "Review",
      dashboardLabel: "Dashboard",
      jobsLabel: "Jobs",
      jobsBadge: null,
      teamLabel: "Directory",
    },
  },
  platform_admin: {
    key: "platform_admin",
    label: "Platform Admin",
    shortLabel: "Platform Admin",
    tagline: "Global control plane",
    summary: "Review org requests, provision workspaces, and govern status.",
    iconName: "sliders",
    pillClass: "bg-role-platform-bg text-role-platform-text border-role-platform-border",
    softPillClass: "bg-role-platform-soft text-role-platform-soft-text border-role-platform-border/35",
    dotClass: "bg-role-platform-dot",
    accentBorderClass: "border-role-platform-border/45",
    softSurfaceClass: "bg-role-platform-soft/75 border-role-platform-border/30",
    capabilities: {
      allowed: [
        "Review pending org requests",
        "Create & inspect organizations",
        "Suspend, reactivate & recover owner",
      ],
      restricted: [
        "Cannot review own org request",
        "No implicit org workspace access",
      ],
    },
    nav: {
      sectionLabel: "Admin",
      dashboardLabel: "Console",
      jobsLabel: "Requests",
      jobsBadge: null,
      teamLabel: "Governance",
    },
  },
  onboarding: {
    key: "onboarding",
    label: "Onboarding",
    shortLabel: "No Workspace",
    tagline: "Account setup & access",
    summary: "Request a workspace or accept an invitation token.",
    iconName: "compass",
    pillClass: "bg-surface-subtle text-ink-secondary border-line-strong",
    softPillClass: "bg-surface-subtle text-ink-secondary border-line",
    dotClass: "bg-ink-muted",
    accentBorderClass: "border-line-strong",
    softSurfaceClass: "bg-surface-subtle/70 border-line",
    capabilities: {
      allowed: [
        "Submit or cancel org request",
        "Accept team invitation token",
        "Manage password & 2FA",
      ],
      restricted: [
        "Join an org to unlock screening",
      ],
    },
    nav: {
      sectionLabel: "Access",
      dashboardLabel: "Onboarding",
      jobsLabel: "Jobs",
      jobsBadge: null,
      teamLabel: "Security",
    },
  },
};

export function normalizeRoleKey(role) {
  if (typeof role !== "string") return null;
  const normalized = role.trim().toLowerCase();
  if (normalized === "platform_admin" || normalized === "onboarding") {
    return normalized;
  }
  return ORG_ROLE_KEYS.has(normalized) ? normalized : null;
}

export function getRoleProfile(roleKey) {
  const normalized = normalizeRoleKey(roleKey);
  return ROLE_EXPERIENCE_PROFILES[normalized ?? "onboarding"];
}

export function resolveAppMode({
  pathname = "/",
  isPlatformAdmin = false,
  activeOrganization = null,
  hasOrganizations = false,
} = {}) {
  const cleanPath = typeof pathname === "string" ? pathname : "/";

  if (
    isPlatformAdmin === true
    && (
      cleanPath.startsWith("/admin")
      || (
        !activeOrganization
        && !hasOrganizations
        && !cleanPath.startsWith("/onboarding")
        && !cleanPath.startsWith("/security")
        && !cleanPath.startsWith("/invitations")
      )
    )
  ) {
    return "platform_admin";
  }

  if (!activeOrganization && (!hasOrganizations || cleanPath.startsWith("/onboarding"))) {
    return "onboarding";
  }

  if (activeOrganization) {
    return "workspace";
  }

  return "onboarding";
}

export function resolveRoleExperience({
  activeRole = null,
  isPlatformAdmin = false,
  hasOrganizations = false,
  activeOrganization = null,
  isActiveOrgSuspended = false,
  pathname = "/",
} = {}) {
  const mode = resolveAppMode({
    pathname,
    isPlatformAdmin,
    activeOrganization,
    hasOrganizations,
  });

  if (mode === "platform_admin") {
    const profile = ROLE_EXPERIENCE_PROFILES.platform_admin;
    return {
      mode,
      roleKey: "platform_admin",
      profile,
      showScoringEngineCard: false,
      showWorkspaceSwitcher: Boolean(hasOrganizations),
      showControlPlaneSwitch: Boolean(hasOrganizations),
      isReadOnly: false,
    };
  }

  if (mode === "onboarding") {
    const roleKey = isPlatformAdmin === true ? "platform_admin" : "onboarding";
    const profile = ROLE_EXPERIENCE_PROFILES[roleKey];
    return {
      mode,
      roleKey,
      profile,
      showScoringEngineCard: false,
      showWorkspaceSwitcher: Boolean(hasOrganizations),
      showControlPlaneSwitch: isPlatformAdmin === true,
      isReadOnly: false,
    };
  }

  const candidateRole = normalizeRoleKey(activeRole ?? activeOrganization?.role);
  const roleKey = ORG_ROLE_KEYS.has(candidateRole) ? candidateRole : "viewer";
  const profile = ROLE_EXPERIENCE_PROFILES[roleKey];

  return {
    mode: "workspace",
    roleKey,
    profile,
    showScoringEngineCard: false,
    showWorkspaceSwitcher: true,
    showControlPlaneSwitch: isPlatformAdmin === true,
    isReadOnly: Boolean(isActiveOrgSuspended) || roleKey === "viewer",
  };
}

export function resolveDefaultJobTab(activeRole) {
  return normalizeRoleKey(activeRole) === "viewer" ? "screening" : "overview";
}

export function summarizeMembersByRole(members) {
  const counts = {
    total: 0,
    owner: 0,
    admin: 0,
    recruiter: 0,
    viewer: 0,
  };
  if (!Array.isArray(members)) return counts;

  for (const member of members) {
    if (!member || typeof member !== "object") continue;
    counts.total += 1;
    const role = normalizeRoleKey(member.role);
    if (role && ORG_ROLE_KEYS.has(role)) {
      counts[role] += 1;
    }
  }
  return counts;
}
