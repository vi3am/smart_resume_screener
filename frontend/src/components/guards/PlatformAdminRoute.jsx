import { Link, Outlet } from "react-router-dom";
import { FiShieldOff } from "react-icons/fi";
import { resolvePlatformAdminRouteAccess } from "../../context/routeAccessLogic.js";
import { useAuth } from "../../hooks/useAuth.js";
import { useOrganization } from "../../hooks/useOrganization.js";
import FullPageLoader from "../feedback/FullPageLoader.jsx";
import Button from "../ui/Button.jsx";

export default function PlatformAdminRoute({ children }) {
  const { user, isBootstrapping } = useAuth();
  const { activeOrganization, hasOrganizations } = useOrganization();
  const decision = resolvePlatformAdminRouteAccess({
    isBootstrapping,
    user,
    activeOrganization,
    hasOrganizations,
  });

  if (decision.action === "loading") {
    return <FullPageLoader label="Verifying administrator privileges..." />;
  }

  if (decision.action === "deny") {
    return (
      <div className="max-w-xl mx-auto py-12">
        <div className="surface-card p-7" role="alert">
          <div className="flex items-start gap-4">
            <div className="h-10 w-10 rounded-lg bg-danger-bg border border-danger-border text-danger-text flex items-center justify-center shrink-0">
              <FiShieldOff className="h-5 w-5" aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <h1 className="text-lg font-semibold text-ink">
                Platform administrator access required
              </h1>
              <p className="text-sm text-ink-secondary mt-1.5 leading-relaxed">
                This route is restricted to platform administrators. Your account does
                not have platform-level permissions.
              </p>
              <div className="mt-5">
                <Button as={Link} to={decision.safeHome}>
                  Return to your workspace
                </Button>
              </div>
            </div>
          </div>
        </div>
      </div>
    );
  }

  return children ?? <Outlet />;
}
