// src/components/ProtectedRoute.jsx
import { Navigate } from "react-router-dom";
import { useAuth } from "../hooks/useAuth";
import { useOrganization } from "../context/OrganizationContext";

function ProtectedRoute({ children }) {
    const { isAuthenticated } = useAuth();
    const { loading, error } = useOrganization();
    if (!isAuthenticated) return <Navigate to="/login" replace />;
    if (loading) return <div className="loading-card"><span className="spinner" />Loading organization…</div>;
    if (error) return <div className="page-content"><div className="alert alert-error" role="alert">{error}</div></div>;
    return children;
}

export default ProtectedRoute;
