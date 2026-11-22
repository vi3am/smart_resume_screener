import { Navigate, Outlet, useLocation } from "react-router-dom";
import { resolveProtectedRouteAccess } from "../../context/routeAccessLogic.js";
import { useAuth } from "../../hooks/useAuth.js";
import FullPageLoader from "../feedback/FullPageLoader.jsx";

export default function ProtectedRoute({ children }) {
  const { isAuthenticated, isBootstrapping } = useAuth();
  const location = useLocation();
  const decision = resolveProtectedRouteAccess({ isBootstrapping, isAuthenticated });

  if (decision.action === "loading") {
    return <FullPageLoader label="Checking your session..." />;
  }

  if (decision.action === "redirect") {
    return <Navigate to={decision.to} replace state={{ from: location }} />;
  }

  return children ?? <Outlet />;
}
