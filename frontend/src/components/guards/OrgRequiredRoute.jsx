import { Navigate, Outlet, useLocation } from "react-router-dom";
import { resolveOrgRequiredRouteAccess } from "../../context/routeAccessLogic.js";
import { useAuth } from "../../hooks/useAuth.js";
import { useOrganization } from "../../hooks/useOrganization.js";
import FullPageLoader from "../feedback/FullPageLoader.jsx";

export default function OrgRequiredRoute({ children }) {
  const { isBootstrapping } = useAuth();
  const { hasOrganizations, activeOrganization } = useOrganization();
  const location = useLocation();
  const decision = resolveOrgRequiredRouteAccess({
    isBootstrapping,
    hasOrganizations,
    activeOrganization,
  });

  if (decision.action === "loading") {
    return <FullPageLoader label="Loading organization access..." />;
  }

  if (decision.action === "redirect") {
    return <Navigate to={decision.to} replace state={{ from: location }} />;
  }

  return children ?? <Outlet />;
}
