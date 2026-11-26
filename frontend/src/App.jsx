import { Navigate, Route, Routes } from "react-router-dom";
import FullPageLoader from "./components/feedback/FullPageLoader.jsx";
import OrgRequiredRoute from "./components/guards/OrgRequiredRoute.jsx";
import PlatformAdminRoute from "./components/guards/PlatformAdminRoute.jsx";
import ProtectedRoute from "./components/guards/ProtectedRoute.jsx";
import AppShell from "./components/layout/AppShell.jsx";
import Toaster from "./components/ui/sonner.jsx";
import { resolveRootRedirectTarget } from "./context/routeAccessLogic.js";
import { useAuth } from "./hooks/useAuth.js";
import { useOrganization } from "./hooks/useOrganization.js";
import AdminOrganizationRequestsPage from "./pages/AdminOrganizationRequestsPage.jsx";
import AdminOrganizationsPage from "./pages/AdminOrganizationsPage.jsx";
import AccountSecurityPage from "./pages/AccountSecurityPage.jsx";
import InvitationAcceptPage from "./pages/InvitationAcceptPage.jsx";
import JobDetailPage from "./pages/JobDetailPage.jsx";
import JobFormPage from "./pages/JobFormPage.jsx";
import JobsListPage from "./pages/JobsListPage.jsx";
import LandingPage from "./pages/LandingPage.jsx";
import LoginPage from "./pages/LoginPage.jsx";
import NotFoundPage from "./pages/NotFoundPage.jsx";
import OnboardingPage from "./pages/OnboardingPage.jsx";
import OrganizationManagementPage from "./pages/OrganizationManagementPage.jsx";
import PlatformAdminLandingPage from "./pages/PlatformAdminLandingPage.jsx";
import RegisterPage from "./pages/RegisterPage.jsx";
import SelectOrganizationPage from "./pages/SelectOrganizationPage.jsx";
import WorkspaceOverviewPage from "./pages/WorkspaceOverviewPage.jsx";

function RootRedirect() {
  const { isAuthenticated, isBootstrapping, isPlatformAdmin } = useAuth();
  const { activeOrganization, hasOrganizations } = useOrganization();

  if (isBootstrapping) {
    return <FullPageLoader label="Restoring your session..." />;
  }

  if (!isAuthenticated) {
    return <LandingPage />;
  }

  const target = resolveRootRedirectTarget({
    isAuthenticated,
    isPlatformAdmin,
    activeOrganization,
    hasOrganizations,
  });

  return <Navigate to={target} replace />;
}

export default function App() {
  return (
    <>
      <Toaster />
      <Routes>
      {/* Public marketing & authentication routes */}
      <Route path="/home" element={<LandingPage />} />
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />

      {/* Invitation acceptance routes (usable by both unauthenticated and authenticated visitors) */}
      <Route path="/invitations/accept" element={<InvitationAcceptPage />} />
      <Route path="/invitations/:token" element={<InvitationAcceptPage />} />

      {/* Root redirect based on verified auth & explicit organization state */}
      <Route path="/" element={<RootRedirect />} />

      {/* Authenticated application shell */}
      <Route element={<ProtectedRoute />}>
        <Route element={<AppShell />}>
          {/* Global authenticated routes (accessible to zero-org users) */}
          <Route path="/onboarding" element={<OnboardingPage />} />
          <Route path="/select-organization" element={<SelectOrganizationPage />} />
          <Route path="/security" element={<AccountSecurityPage />} />

          {/* Organization-scoped routes (require explicitly selected, verified org) */}
          <Route element={<OrgRequiredRoute />}>
            <Route path="/workspace" element={<WorkspaceOverviewPage />} />
            <Route path="/jobs" element={<JobsListPage />} />
            <Route path="/jobs/new" element={<JobFormPage />} />
            <Route path="/jobs/:jobId" element={<JobDetailPage />} />
            <Route path="/jobs/:jobId/edit" element={<JobFormPage />} />
            <Route path="/organization" element={<OrganizationManagementPage />} />
          </Route>

          {/* Platform Admin routes (strictly user.is_platform_admin === true) */}
          <Route element={<PlatformAdminRoute />}>
            <Route path="/admin" element={<PlatformAdminLandingPage />} />
            <Route path="/admin/requests" element={<AdminOrganizationRequestsPage />} />
            <Route path="/admin/organizations" element={<AdminOrganizationsPage />} />
          </Route>
        </Route>
      </Route>

      {/* Explicit 404 page */}
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  </>
  );
}
