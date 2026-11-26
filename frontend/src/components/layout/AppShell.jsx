import { useCallback, useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  FiBriefcase,
  FiCompass,
  FiGrid,
  FiInbox,
  FiLayers,
  FiLock,
  FiLogOut,
  FiMenu,
  FiShield,
  FiSliders,
  FiUsers,
  FiX,
} from "react-icons/fi";
import { useAuth } from "../../hooks/useAuth.js";
import { useOrganization } from "../../hooks/useOrganization.js";
import { resolveRoleExperience } from "../../utils/roleExperience.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import BrandMark from "../ui/BrandMark.jsx";
import Button from "../ui/Button.jsx";
import OrganizationSwitcher from "./OrganizationSwitcher.jsx";

const ROUTE_TITLES = [
  { prefix: "/workspace", label: "Workspace overview" },
  { prefix: "/jobs", label: "Job postings" },
  { prefix: "/organization", label: "Organization management" },
  { prefix: "/onboarding", label: "Onboarding and access" },
  { prefix: "/select-organization", label: "Select organization" },
  { prefix: "/security", label: "Account security" },
  { prefix: "/invitations", label: "Organization invitation" },
  { prefix: "/admin/requests", label: "Organization requests" },
  { prefix: "/admin/organizations", label: "Organization governance" },
  { prefix: "/admin", label: "Platform administration" },
];

const FOCUSABLE_SELECTOR = [
  'a[href]:not([tabindex="-1"])',
  'button:not(:disabled):not([tabindex="-1"])',
  'select:not(:disabled):not([tabindex="-1"])',
  'input:not(:disabled):not([tabindex="-1"])',
  'textarea:not(:disabled):not([tabindex="-1"])',
  '[tabindex]:not([tabindex="-1"])',
].join(", ");

function resolvePageTitle(pathname) {
  const match = ROUTE_TITLES.find((item) => pathname.startsWith(item.prefix));
  return match ? match.label : "Workspace";
}

function getUserInitials(user) {
  const source = user?.full_name?.trim() || user?.email?.trim() || "U";
  const parts = source.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }
  return source.slice(0, 2).toUpperCase();
}

function SidebarNavItem({ to, icon, label, badge, end = false, onNavigate }) {
  const Icon = icon;
  return (
    <li>
      <NavLink
        to={to}
        end={end}
        onClick={onNavigate}
        className={({ isActive }) =>
          `group relative flex items-center justify-between gap-2.5 min-h-10 rounded-full transition-all duration-150 ${
            isActive
              ? "bg-[#111111] text-white font-medium pl-1.5 pr-3.5 py-1.5 shadow-[0_6px_16px_-6px_rgba(17,17,17,0.35)]"
              : "text-ink-secondary font-medium px-2.5 py-2 hover:text-ink hover:bg-surface-subtle"
          }`
        }
      >
        {({ isActive }) => (
          <>
            <span className="flex items-center gap-2.5 min-w-0">
              <span
                className={`h-7 w-7 rounded-full flex items-center justify-center shrink-0 transition-colors ${
                  isActive
                    ? "bg-white text-[#111111]"
                    : "bg-transparent text-ink-muted group-hover:text-ink"
                }`}
                aria-hidden="true"
              >
                <Icon className="h-3.5 w-3.5" />
              </span>
              <span className="truncate text-[13.5px]">{label}</span>
            </span>
            {badge && (
              <span
                className={`rounded-full px-2 py-0.5 text-[10px] font-semibold tabular-nums ${
                  isActive
                    ? "bg-white/20 text-white"
                    : "bg-surface-subtle text-ink-secondary border border-line"
                }`}
              >
                {badge}
              </span>
            )}
          </>
        )}
      </NavLink>
    </li>
  );
}

export default function AppShell({ children }) {
  const { user, isPlatformAdmin, logout, authNotice, clearAuthNotice } = useAuth();
  const {
    hasOrganizations,
    activeOrganization,
    activeRole,
    isSwitching,
    isActiveOrgSuspended,
    activeSuspensionReason,
  } = useOrganization();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();

  const mainRef = useRef(null);
  const menuTriggerRef = useRef(null);
  const drawerRef = useRef(null);
  const closeButtonRef = useRef(null);
  const restoreFocusOnCloseRef = useRef(true);
  const prevPathnameRef = useRef(location.pathname);

  const pageTitle = resolvePageTitle(location.pathname);
  const roleExperience = resolveRoleExperience({
    activeRole,
    isPlatformAdmin,
    hasOrganizations,
    activeOrganization,
    isActiveOrgSuspended,
    pathname: location.pathname,
  });
  const {
    mode,
    roleKey,
    profile,
    showWorkspaceSwitcher,
  } = roleExperience;

  useEffect(() => {
    document.title = `${pageTitle} — Smart Resume Screener`;
  }, [pageTitle]);

  useEffect(() => {
    if (prevPathnameRef.current !== location.pathname) {
      prevPathnameRef.current = location.pathname;
      mainRef.current?.focus({ preventScroll: true });
    }
  }, [location.pathname]);

  const closeMobileDrawer = useCallback((restoreFocus = true) => {
    restoreFocusOnCloseRef.current = restoreFocus;
    setMobileOpen(false);
  }, []);

  const handleNavigateFromSidebar = useCallback(() => {
    closeMobileDrawer(false);
  }, [closeMobileDrawer]);

  useEffect(() => {
    if (!mobileOpen) return undefined;

    const triggerElement = menuTriggerRef.current;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeButtonRef.current?.focus();

    function handleKeyDown(event) {
      if (event.key === "Escape") {
        event.preventDefault();
        closeMobileDrawer(true);
        return;
      }

      if (event.key !== "Tab" || !drawerRef.current) return;

      const focusable = Array.from(
        drawerRef.current.querySelectorAll(FOCUSABLE_SELECTOR),
      );
      if (focusable.length === 0) return;

      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const active = document.activeElement;

      if (event.shiftKey) {
        if (active === first || !drawerRef.current.contains(active)) {
          event.preventDefault();
          last.focus();
        }
      } else if (active === last || !drawerRef.current.contains(active)) {
        event.preventDefault();
        first.focus();
      }
    }

    document.addEventListener("keydown", handleKeyDown);

    return () => {
      document.body.style.overflow = previousOverflow;
      document.removeEventListener("keydown", handleKeyDown);
      if (restoreFocusOnCloseRef.current) {
        triggerElement?.focus();
      }
      restoreFocusOnCloseRef.current = true;
    };
  }, [mobileOpen, closeMobileDrawer]);

  async function handleSignOut() {
    setSigningOut(true);
    try {
      await logout();
      navigate("/login", { replace: true });
    } finally {
      setSigningOut(false);
    }
  }

  function renderAdminNavGroup(idPrefix, isMobile) {
    if (!isPlatformAdmin) return null;
    const adminHeadingId = `${idPrefix}-nav-admin`;
    return (
      <div role="group" aria-labelledby={adminHeadingId}>
        <p
          id={adminHeadingId}
          className="px-3 mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-ink-muted/80"
        >
          Control Plane
        </p>
        <ul className="space-y-0.5">
          <SidebarNavItem
            to="/admin"
            icon={FiShield}
            label="Console"
            end
            onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
          />
          <SidebarNavItem
            to="/admin/requests"
            icon={FiInbox}
            label="Requests"
            onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
          />
          <SidebarNavItem
            to="/admin/organizations"
            icon={FiSliders}
            label="Governance"
            onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
          />
        </ul>
      </div>
    );
  }

  function renderSidebarContent(idPrefix) {
    const isMobile = idPrefix === "mobile";
    const workspaceHeadingId = `${idPrefix}-nav-workspace`;
    const accessHeadingId = `${idPrefix}-nav-access`;
    const supportHeadingId = `${idPrefix}-nav-support`;
    const brandDestination =
      mode === "platform_admin"
        ? "/admin"
        : activeOrganization
          ? "/workspace"
          : hasOrganizations
            ? "/select-organization"
            : "/onboarding";

    return (
      <div className="flex h-full flex-col bg-white overflow-hidden">
        <div className="h-16 px-5 border-b border-line flex items-center justify-between gap-2 shrink-0">
          <Link
            to={brandDestination}
            onClick={isMobile ? handleNavigateFromSidebar : undefined}
            className="inline-flex items-center gap-2.5 min-w-0 min-h-10 group"
          >
            <BrandMark size="sm" />
            <span className="font-display text-[15px] font-semibold text-ink tracking-[-0.01em] truncate">
              Screener
            </span>
          </Link>
          {isMobile && (
            <button
              ref={closeButtonRef}
              type="button"
              onClick={() => closeMobileDrawer(true)}
              aria-label="Close navigation menu"
              className="lg:hidden min-h-9 min-w-9 -mr-1 inline-flex items-center justify-center rounded-lg text-ink-muted hover:text-ink hover:bg-surface-hover transition-colors"
            >
              <FiX className="h-5 w-5" aria-hidden="true" />
            </button>
          )}
        </div>

        {showWorkspaceSwitcher && (
          <div className="px-3.5 pt-3.5 pb-2">
            <OrganizationSwitcher
              idPrefix={idPrefix}
              hideEmptyCard={mode === "platform_admin"}
              onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
            />
          </div>
        )}

        <nav
          className="flex-1 overflow-y-auto overscroll-contain px-3.5 py-3 space-y-5"
          aria-label="Primary navigation"
        >
          {mode === "platform_admin" && renderAdminNavGroup(idPrefix, isMobile)}

          {activeOrganization && (
            <div role="group" aria-labelledby={workspaceHeadingId}>
              <p
                id={workspaceHeadingId}
                className="px-3 mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-ink-muted/80"
              >
                {profile.nav.sectionLabel}
              </p>
              <ul className="space-y-0.5">
                <SidebarNavItem
                  to="/workspace"
                  icon={FiGrid}
                  label={profile.nav.dashboardLabel}
                  end
                  onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
                />
                <SidebarNavItem
                  to="/jobs"
                  icon={FiBriefcase}
                  label={profile.nav.jobsLabel}
                  badge={profile.nav.jobsBadge}
                  onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
                />
                <SidebarNavItem
                  to="/organization"
                  icon={FiUsers}
                  label={profile.nav.teamLabel}
                  onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
                />
              </ul>
            </div>
          )}

          {(hasOrganizations || mode !== "platform_admin") && (
            <div role="group" aria-labelledby={accessHeadingId}>
              <p
                id={accessHeadingId}
                className="px-3 mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-ink-muted/80"
              >
                {mode === "onboarding" ? "Access" : "Workspaces"}
              </p>
              <ul className="space-y-0.5">
                {hasOrganizations && (
                  <SidebarNavItem
                    to="/select-organization"
                    icon={FiLayers}
                    label="Organizations"
                    onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
                  />
                )}
                <SidebarNavItem
                  to="/onboarding"
                  icon={FiCompass}
                  label="Onboarding"
                  onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
                />
              </ul>
            </div>
          )}

          {mode !== "platform_admin" && isPlatformAdmin && (
            <div className="pt-2 border-t border-line">
              {renderAdminNavGroup(idPrefix, isMobile)}
            </div>
          )}

          <div role="group" aria-labelledby={supportHeadingId}>
            <p
              id={supportHeadingId}
              className="px-3 mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-ink-muted/80"
            >
              Support
            </p>
            <ul className="space-y-0.5">
              <SidebarNavItem
                to="/security"
                icon={FiLock}
                label="Account security"
                onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
              />
            </ul>
          </div>
        </nav>

        {/* Apex / Jobgio Pinned Profile & Logout Footer */}
        <div className="border-t border-line p-3.5 bg-white shrink-0">
          <div className="flex items-center justify-between gap-2.5 rounded-2xl border border-line bg-surface-subtle/45 px-3 py-2.5">
            <div className="flex items-center gap-2.5 min-w-0">
              <span
                className="h-8 w-8 rounded-full bg-[#111111] text-white font-display font-semibold text-xs flex items-center justify-center shrink-0"
                aria-hidden="true"
              >
                {getUserInitials(user)}
              </span>
              <div className="min-w-0">
                <p className="text-xs font-semibold text-ink truncate">
                  {user?.full_name || user?.email}
                </p>
                <p className="text-[11px] text-ink-muted truncate">
                  {user?.full_name
                    ? user?.email
                    : activeOrganization?.name || profile.tagline}
                </p>
              </div>
            </div>

            <button
              type="button"
              disabled={signingOut}
              onClick={handleSignOut}
              aria-label={signingOut ? "Signing out..." : "Sign out"}
              title={signingOut ? "Signing out..." : "Sign out"}
              className="h-8 w-8 rounded-full inline-flex items-center justify-center text-ink-muted hover:text-ink hover:bg-surface transition-colors shrink-0 disabled:opacity-50"
            >
              <FiLogOut className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-dvh bg-canvas flex">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-[var(--z-toast)] focus:rounded-lg focus:bg-brand focus:px-4 focus:py-2.5 focus:text-sm focus:font-semibold focus:text-white focus:shadow-sm"
      >
        Skip to main content
      </a>

      {/* Desktop Fixed White Sidebar */}
      <aside
        className="hidden lg:block w-[252px] bg-white border-r border-line fixed inset-y-0 left-0 z-[var(--z-sidebar)]"
        aria-label="Workspace sidebar"
      >
        {renderSidebarContent("desktop")}
      </aside>

      {/* Mobile navigation drawer */}
      {mobileOpen && (
        <div
          className="lg:hidden fixed inset-0 z-[var(--z-modal)] flex"
          role="dialog"
          aria-modal="true"
          aria-label="Navigation menu"
        >
          <div
            onClick={() => closeMobileDrawer(true)}
            aria-hidden="true"
            className="modal-backdrop fixed inset-0 bg-slate-900/40 backdrop-blur-[2px]"
          />
          <aside
            ref={drawerRef}
            className="drawer-panel-left relative z-10 w-[280px] max-w-[85vw] h-full bg-white border-r border-line shadow-[var(--shadow-drawer)]"
          >
            {renderSidebarContent("mobile")}
          </aside>
        </div>
      )}

      {/* Main Enterprise Workspace Column */}
      <div className="flex-1 min-w-0 flex flex-col lg:pl-[252px] bg-canvas">
        {/* Minimal Translucent Topbar */}
        <header className="sticky top-0 z-[var(--z-sticky)] h-16 bg-canvas/85 backdrop-blur-md border-b border-line px-4 sm:px-6 lg:px-8 flex items-center justify-between gap-4">
          <div className="flex items-center gap-2.5 min-w-0 flex-1">
            <button
              ref={menuTriggerRef}
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              aria-expanded={mobileOpen}
              className="lg:hidden min-h-9.5 min-w-9.5 -ml-1 inline-flex items-center justify-center rounded-full border border-line bg-white text-ink-secondary hover:text-ink transition-colors"
            >
              <FiMenu className="h-4 w-4" aria-hidden="true" />
            </button>

            <span className="font-display text-sm font-semibold text-ink truncate">
              {pageTitle}
            </span>

            {mode === "workspace" && roleKey === "viewer" && !isActiveOrgSuspended && (
              <span className="hidden sm:inline-flex items-center gap-1.5 rounded-full bg-role-viewer-bg text-role-viewer-text border border-role-viewer-border px-2.5 py-0.5 text-[11px] font-medium shrink-0">
                Review mode
              </span>
            )}
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            <span role="status" aria-live="polite" className="text-xs font-medium text-ink">
              {isSwitching ? "Switching..." : ""}
            </span>
          </div>
        </header>

        {/* Main Workspace Canvas */}
        <main
          ref={mainRef}
          id="main-content"
          tabIndex={-1}
          className="flex-1 w-full focus:outline-none"
        >
          <div className="max-w-[1240px] mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-7">
            <div className="space-y-4 mb-6 empty:mb-0">
              {authNotice && (
                <GlobalNoticeBanner
                  variant="warning"
                  title="Session notice"
                  message={authNotice}
                  onDismiss={clearAuthNotice}
                />
              )}

              {isActiveOrgSuspended && activeOrganization && (
                <GlobalNoticeBanner
                  variant="warning"
                  title={`${activeOrganization.name} is currently suspended`}
                  message={
                    activeSuspensionReason
                    || "Workspace actions are temporarily unavailable while this organization is suspended. Switch to another workspace or contact an administrator."
                  }
                  action={
                    <Button
                      as={Link}
                      to="/select-organization"
                      variant="secondary"
                      size="sm"
                    >
                      Switch organization
                    </Button>
                  }
                />
              )}
            </div>

            {children ?? <Outlet />}
          </div>
        </main>
      </div>
    </div>
  );
}
