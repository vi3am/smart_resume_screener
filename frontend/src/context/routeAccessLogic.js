export function resolveProtectedRouteAccess({ isBootstrapping, isAuthenticated }) {
  if (isBootstrapping) return { action: "loading" };
  if (!isAuthenticated) return { action: "redirect", to: "/login" };
  return { action: "allow" };
}

export function resolveOrgRequiredRouteAccess({
  isBootstrapping,
  hasOrganizations,
  activeOrganization,
}) {
  if (isBootstrapping) return { action: "loading" };
  if (!hasOrganizations) return { action: "redirect", to: "/onboarding" };
  if (!activeOrganization) return { action: "redirect", to: "/select-organization" };
  return { action: "allow" };
}

export function resolveRootRedirectTarget({
  isAuthenticated,
  activeOrganization,
  hasOrganizations,
}) {
  if (!isAuthenticated) return "/login";
  if (activeOrganization) return "/workspace";
  if (hasOrganizations) return "/select-organization";
  return "/onboarding";
}
