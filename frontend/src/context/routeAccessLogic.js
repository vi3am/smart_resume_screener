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

export function resolvePlatformAdminRouteAccess({
  isBootstrapping,
  user,
  activeOrganization,
  hasOrganizations,
}) {
  if (isBootstrapping) return { action: "loading" };
  if (user?.is_platform_admin === true) return { action: "allow" };

  const safeHome = activeOrganization
    ? "/workspace"
    : hasOrganizations
      ? "/select-organization"
      : "/onboarding";

  return { action: "deny", safeHome };
}

export function resolveRootRedirectTarget({
  isAuthenticated,
  isPlatformAdmin,
  activeOrganization,
  hasOrganizations,
}) {
  if (!isAuthenticated) return "/login";
  if (activeOrganization) return "/workspace";
  if (hasOrganizations) return "/select-organization";
  if (isPlatformAdmin) return "/admin";
  return "/onboarding";
}
