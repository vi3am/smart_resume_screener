import { Suspense, lazy } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import FullPageLoader from "./components/feedback/FullPageLoader.jsx";
import OrgRequiredRoute from "./components/guards/OrgRequiredRoute.jsx";
import ProtectedRoute from "./components/guards/ProtectedRoute.jsx";
import AppShell from "./components/layout/AppShell.jsx";
import Toaster from "./components/ui/sonner.jsx";
import { resolveRootRedirectTarget } from "./context/routeAccessLogic.js";
import { useAuth } from "./hooks/useAuth.js";
import { useOrganization } from "./hooks/useOrganization.js";

const AccountSecurityPage = lazy(() => import("./pages/AccountSecurityPage.jsx"));
const ForgotPasswordPage = lazy(() => import("./pages/ForgotPasswordPage.jsx"));
const InvitationAcceptPage = lazy(() => import("./pages/InvitationAcceptPage.jsx"));
const JobDetailPage = lazy(() => import("./pages/JobDetailPage.jsx"));
const JobFormPage = lazy(() => import("./pages/JobFormPage.jsx"));
const JobsListPage = lazy(() => import("./pages/JobsListPage.jsx"));
const LandingPage = lazy(() => import("./pages/LandingPage.jsx"));
const LoginPage = lazy(() => import("./pages/LoginPage.jsx"));
const NotFoundPage = lazy(() => import("./pages/NotFoundPage.jsx"));
const OnboardingPage = lazy(() => import("./pages/OnboardingPage.jsx"));
const OrganizationManagementPage = lazy(() => import("./pages/OrganizationManagementPage.jsx"));
const RegisterPage = lazy(() => import("./pages/RegisterPage.jsx"));
const SelectOrganizationPage = lazy(() => import("./pages/SelectOrganizationPage.jsx"));
const WorkspaceOverviewPage = lazy(() => import("./pages/WorkspaceOverviewPage.jsx"));

function RootRedirect() {
  const { isAuthenticated, isBootstrapping } = useAuth();
  const { activeOrganization, hasOrganizations } = useOrganization();

  if (isBootstrapping) {
    return <FullPageLoader label="Restoring your session..." />;
  }

  if (!isAuthenticated) {
    return <LandingPage />;
  }

  const target = resolveRootRedirectTarget({
    isAuthenticated,
    activeOrganization,
    hasOrganizations,
  });

  return <Navigate to={target} replace />;
}

export default function App() {
  return (
    <>
      <Toaster />
      <Suspense fallback={<FullPageLoader label="Loading page..." />}>
        <Routes>
          {/* Public marketing & authentication routes */}
          <Route path="/home" element={<LandingPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />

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
            </Route>
          </Route>

          {/* Explicit 404 page */}
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </Suspense>
    </>
  );
}
