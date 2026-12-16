/**
 * Verified organization context header routing.
 *
 * Security & contract rules:
 * - Only attach X-Organization-ID after the selected ID has been explicitly
 *   selected and verified against /auth/me memberships.
 * - Never attach X-Organization-ID to global endpoints (auth, health,
 *   organization requests, invitation acceptance, Platform Admin status/lifecycle,
 *   or collection-level /organizations endpoints).
 * - For path-scoped /organizations/{id}/... endpoints, never attach a mismatched
 *   X-Organization-ID header (the backend rejects mismatches with HTTP 400).
 */

let verifiedOrganizationId = null;

export function normalizeApiPath(rawUrl) {
  if (typeof rawUrl !== "string" || !rawUrl.trim()) return "";

  let path = rawUrl.trim();
  if (/^https?:\/\//i.test(path)) {
    try {
      path = new URL(path).pathname;
    } catch {
      return "";
    }
  }

  const queryIndex = path.indexOf("?");
  if (queryIndex !== -1) path = path.slice(0, queryIndex);
  const hashIndex = path.indexOf("#");
  if (hashIndex !== -1) path = path.slice(0, hashIndex);

  if (path.startsWith("/api/")) {
    path = path.slice(4);
  } else if (path === "/api") {
    path = "/";
  }

  if (!path.startsWith("/")) {
    path = `/${path}`;
  }

  return path;
}

export function isGlobalApiPath(rawUrl) {
  const path = normalizeApiPath(rawUrl);
  if (!path || path === "/") return true;

  if (path === "/auth" || path.startsWith("/auth/")) return true;
  if (path === "/organization-requests" || path.startsWith("/organization-requests/")) return true;
  if (path === "/organizations" || path === "/organizations/") return true;
  if (path === "/organizations/quota" || path === "/organizations/quota/") return true;
  if (path.startsWith("/organizations/invitations")) return true;
  if (/^\/organizations\/\d+\/(suspend|reactivate|status|recover-ownership)\/?$/.test(path)) return true;
  if (/^\/organizations\/\d+\/admin(?:\/.*)?$/.test(path)) return true;

  return false;
}

export function extractPathOrganizationId(rawUrl) {
  const path = normalizeApiPath(rawUrl);
  const match = path.match(/^\/organizations\/(\d+)(?:\/|$)/);
  return match ? match[1] : null;
}

export function setVerifiedOrganizationId(organizationId) {
  if (organizationId === null || organizationId === undefined || organizationId === "") {
    verifiedOrganizationId = null;
    return;
  }
  const normalized = String(organizationId).trim();
  verifiedOrganizationId = /^\d+$/.test(normalized) && Number(normalized) > 0
    ? normalized
    : null;
}

export function getVerifiedOrganizationId() {
  return verifiedOrganizationId;
}

export function clearVerifiedOrganizationId() {
  verifiedOrganizationId = null;
}

export function resolveOrganizationHeader(rawUrl, config = {}, activeOrgId = verifiedOrganizationId) {
  if (config?.skipOrgHeader === true) return null;
  if (!activeOrgId) return null;
  if (isGlobalApiPath(rawUrl)) return null;

  const pathOrgId = extractPathOrganizationId(rawUrl);
  if (pathOrgId && pathOrgId !== String(activeOrgId)) {
    return null;
  }

  return String(activeOrgId);
}

export function isOrganizationSuspendedError(error) {
  const status = error?.response?.status;
  if (status !== 409) return false;

  const detail = error?.response?.data?.detail;
  return typeof detail === "string" && detail.toLowerCase().includes("suspended");
}

/**
 * Resolves which organization ID should be marked suspended from a 409 response.
 * Global endpoints (such as invitation acceptance for another organization) must
 * never falsely mark the user's currently selected active workspace as suspended.
 */
export function resolveSuspendedOrganizationId(error, headerOrgId = null) {
  if (!isOrganizationSuspendedError(error)) return null;

  const config = error?.config ?? {};
  if (config.skipOrgHeader === true || isGlobalApiPath(config.url)) {
    return null;
  }

  const candidate = headerOrgId ?? extractPathOrganizationId(config.url);
  if (candidate === null || candidate === undefined || candidate === "") {
    return null;
  }

  const normalized = String(candidate).trim();
  return /^\d+$/.test(normalized) && Number(normalized) > 0 ? normalized : null;
}
