/**
 * Frontend role-permission helpers aligned with backend organization_access.py.
 *
 * These checks guide UI visibility and prevent accidental actions, while the
 * FastAPI backend remains authoritative for all authorization and suspension rules.
 */

const JOB_WRITE_ROLES = new Set(["owner", "admin", "recruiter"]);
const JOB_DELETE_ROLES = new Set(["owner", "admin"]);

function normalizeRole(role) {
  if (typeof role !== "string") return null;
  const trimmed = role.trim().toLowerCase();
  return trimmed || null;
}

function resolveRoleFromContext(orgContext) {
  if (!orgContext || typeof orgContext !== "object") return null;
  if (orgContext.activeOrganization === null) return null;
  const candidate = orgContext.activeRole ?? orgContext.activeOrganization?.role ?? null;
  return normalizeRole(candidate);
}

function isOrganizationSuspended(orgContext) {
  if (!orgContext || typeof orgContext !== "object") return true;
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

export function canWriteJobs(orgContext) {
  if (isOrganizationSuspended(orgContext)) return false;
  const role = resolveRoleFromContext(orgContext);
  return role !== null && JOB_WRITE_ROLES.has(role);
}

export function canDeleteJobs(orgContext) {
  if (isOrganizationSuspended(orgContext)) return false;
  const role = resolveRoleFromContext(orgContext);
  return role !== null && JOB_DELETE_ROLES.has(role);
}

export function isReadOnlyOrg(orgContext) {
  return !canWriteJobs(orgContext);
}
