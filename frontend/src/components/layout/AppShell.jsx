import { useCallback, useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  LuBriefcaseBusiness,
  LuBuilding2,
  LuCompass,
  LuLayoutDashboard,
  LuLogOut,
  LuMenu,
  LuShieldCheck,
  LuUser,
  LuUsers,
  LuX,
} from "react-icons/lu";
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
          `group relative flex items-center justify-between gap-2.5 min-h-9.5 rounded-[12px] px-2.5 py-1.5 transition-all duration-150 ${
            isActive
              ? "bg-[#f2f2ee] text-[#111111] font-semibold before:content-[''] before:absolute before:left-0 before:top-2 before:bottom-2 before:w-[3px] before:rounded-r-full before:bg-[#111111]"
              : "text-[#595959] font-medium hover:text-[#111111] hover:bg-[#f7f7f5]"
          }`
        }
      >
        {({ isActive }) => (
          <>
            <span className="flex items-center gap-2.5 min-w-0">
              <Icon
                className={`h-4 w-4 shrink-0 transition-colors ${
                  isActive
                    ? "text-[#111111]"
                    : "text-[#7c7c79] group-hover:text-[#111111]"
                }`}
                aria-hidden="true"
              />
              <span className="truncate text-[13.5px]">{label}</span>
            </span>
            {badge && (
              <span
                className={`rounded-full px-2 py-0.5 text-[10px] font-semibold tabular-nums ${
                  isActive
                    ? "bg-white text-[#111111] border border-[#e6e6e1]"
                    : "bg-[#f2f2ee] text-[#595959]"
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
  const { user, logout, authNotice, clearAuthNotice } = useAuth();
  const {
    hasOrganizations,
    activeOrganization,
    activeRole,
    isSwitching,
    isActiveOrgSuspended,
    activeSuspensionReason,
  } = useOrganization();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [profileMenuPathname, setProfileMenuPathname] = useState(null);
  const [signingOut, setSigningOut] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();

  const mainRef = useRef(null);
  const menuTriggerRef = useRef(null);
  const drawerRef = useRef(null);
  const closeButtonRef = useRef(null);
  const profileMenuRef = useRef(null);
  const profileTriggerRef = useRef(null);
  const restoreFocusOnCloseRef = useRef(true);
  const prevPathnameRef = useRef(location.pathname);

  const profileMenuOpen = profileMenuPathname === location.pathname;

  const pageTitle = resolvePageTitle(location.pathname);
  const roleExperience = resolveRoleExperience({
    activeRole,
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

  useEffect(() => {
    if (!profileMenuOpen) return undefined;

    function handleMouseDown(event) {
      if (!profileMenuRef.current?.contains(event.target)) {
        setProfileMenuPathname(null);
      }
    }

    function handleKeyDown(event) {
      if (event.key === "Escape") {
        event.preventDefault();
        setProfileMenuPathname(null);
        profileTriggerRef.current?.focus();
      }
    }

    document.addEventListener("mousedown", handleMouseDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleMouseDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [profileMenuOpen]);

  async function handleSignOut() {
    setProfileMenuPathname(null);
    setSigningOut(true);
    try {
      await logout();
      navigate("/login", { replace: true });
    } finally {
      setSigningOut(false);
    }
  }

  function renderSidebarContent(idPrefix) {
    const isMobile = idPrefix === "mobile";
    const workspaceHeadingId = `${idPrefix}-nav-workspace`;
    const accessHeadingId = `${idPrefix}-nav-access`;
    const supportHeadingId = `${idPrefix}-nav-support`;
    const brandDestination = activeOrganization
      ? "/workspace"
      : hasOrganizations
        ? "/select-organization"
        : "/onboarding";
    const workspaceSectionLabel =
      roleKey === "owner" || roleKey === "admin" ? "Workspace" : profile.nav.sectionLabel;

    return (
      <div className="flex h-full flex-col bg-white overflow-hidden">
        <div className="h-14 px-5 border-b border-line flex items-center justify-between gap-2 shrink-0">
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
              <LuX className="h-5 w-5" aria-hidden="true" />
            </button>
          )}
        </div>

        {showWorkspaceSwitcher && (
          <div className="px-3.5 pt-3 pb-1">
            <OrganizationSwitcher
              idPrefix={idPrefix}
              onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
            />
          </div>
        )}

        <nav
          className="flex-1 overflow-y-auto overscroll-contain px-3.5 py-3 space-y-4"
          aria-label="Primary navigation"
        >
          {activeOrganization && (
            <div role="group" aria-labelledby={workspaceHeadingId}>
              <p
                id={workspaceHeadingId}
                className="px-2.5 mb-1 text-[11px] font-semibold uppercase tracking-wider text-ink-muted/80"
              >
                {workspaceSectionLabel}
              </p>
              <ul className="space-y-0.5">
                <SidebarNavItem
                  to="/workspace"
                  icon={LuLayoutDashboard}
                  label={profile.nav.dashboardLabel}
                  end
                  onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
                />
                <SidebarNavItem
                  to="/jobs"
                  icon={LuBriefcaseBusiness}
                  label={profile.nav.jobsLabel}
                  onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
                />
                <SidebarNavItem
                  to="/organization"
                  icon={LuUsers}
                  label={profile.nav.teamLabel}
                  onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
                />
              </ul>
            </div>
          )}

          <div role="group" aria-labelledby={accessHeadingId}>
            <p
              id={accessHeadingId}
              className="px-2.5 mb-1 text-[11px] font-semibold uppercase tracking-wider text-ink-muted/80"
            >
              {mode === "onboarding" ? "Access" : "Workspaces"}
            </p>
            <ul className="space-y-0.5">
              {hasOrganizations && (
                <SidebarNavItem
                  to="/select-organization"
                  icon={LuBuilding2}
                  label="Organizations"
                  onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
                />
              )}
              <SidebarNavItem
                to="/onboarding"
                icon={LuCompass}
                label="Onboarding"
                onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
              />
            </ul>
          </div>

          <div role="group" aria-labelledby={supportHeadingId}>
            <p
              id={supportHeadingId}
              className="px-2.5 mb-1 text-[11px] font-semibold uppercase tracking-wider text-ink-muted/80"
            >
              Support
            </p>
            <ul className="space-y-0.5">
              <SidebarNavItem
                to="/security"
                icon={LuShieldCheck}
                label="Account security"
                onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
              />
            </ul>
          </div>
        </nav>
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
        {/* Crisp White Topbar — synchronized container width & padding with content */}
        <header className="sticky top-0 z-[var(--z-sticky)] h-14 bg-white/90 backdrop-blur-md border-b border-[#e6e6e1]">
          <div className="max-w-[1360px] mx-auto h-full px-4 sm:px-6 flex items-center justify-between gap-4">
            <div className="flex items-center gap-2.5 min-w-0 flex-1">
              <button
                ref={menuTriggerRef}
                type="button"
                onClick={() => setMobileOpen(true)}
                aria-label="Open navigation menu"
                aria-expanded={mobileOpen}
                className="lg:hidden min-h-9 min-w-9 -ml-1 inline-flex items-center justify-center rounded-full border border-line bg-white text-ink-secondary hover:text-ink transition-colors"
              >
                <LuMenu className="h-4 w-4" aria-hidden="true" />
              </button>

              <span className="font-display text-sm font-semibold text-[#111111] truncate">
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

              <div ref={profileMenuRef} className="relative">
                <button
                  ref={profileTriggerRef}
                  type="button"
                  onClick={() =>
                    setProfileMenuPathname((prev) =>
                      prev === location.pathname ? null : location.pathname,
                    )
                  }
                  aria-label="Account menu"
                  aria-haspopup="menu"
                  aria-expanded={profileMenuOpen}
                  aria-controls="topbar-profile-menu"
                  className="h-9 w-9 rounded-full p-0.5 bg-white border border-[#e6e6e1] shadow-[0_1px_2px_rgba(17,17,17,0.06)] hover:border-[#111111]/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#111111]/20 transition-all cursor-pointer flex items-center justify-center"
                >
                  <span
                    className="h-full w-full rounded-full bg-[#111111] text-white font-display font-semibold text-[11px] flex items-center justify-center"
                    aria-hidden="true"
                  >
                    {getUserInitials(user)}
                  </span>
                </button>

                {profileMenuOpen && (
                  <div
                    id="topbar-profile-menu"
                    role="menu"
                    aria-label="Account actions"
                    className="absolute right-0 mt-2.5 w-[264px] rounded-[20px] border border-[#e6e6e1] bg-white shadow-[0_16px_38px_-10px_rgba(17,17,17,0.14),0_2px_8px_rgba(17,17,17,0.05)] overflow-hidden z-[var(--z-popover,50)]"
                  >
                    <div className="px-4 py-3.5 flex items-center gap-3">
                      <span
                        className="h-11 w-11 rounded-full bg-[#111111] text-white font-display font-semibold text-sm flex items-center justify-center shrink-0"
                        aria-hidden="true"
                      >
                        {getUserInitials(user)}
                      </span>
                      <div className="min-w-0">
                        <p className="text-[14.5px] font-semibold text-[#111111] tracking-[-0.01em] truncate">
                          {user?.full_name || "Account"}
                        </p>
                        <p className="text-[12.5px] text-[#6b6b6b] truncate mt-0.5">
                          {user?.email || activeOrganization?.name || ""}
                        </p>
                      </div>
                    </div>

                    <div className="h-px bg-[#ecece7] mx-3.5" aria-hidden="true" />

                    <div className="p-2 space-y-0.5">
                      <Link
                        to="/security"
                        role="menuitem"
                        onClick={() => setProfileMenuPathname(null)}
                        className="group flex w-full items-center gap-3 rounded-[12px] px-3 py-2.5 text-[13.5px] font-medium text-[#111111] hover:bg-[#f7f7f5] transition-colors"
                      >
                        <LuUser
                          className="h-[17px] w-[17px] text-[#595959] group-hover:text-[#111111] shrink-0 transition-colors"
                          aria-hidden="true"
                        />
                        <span>Account security</span>
                      </Link>

                      {hasOrganizations && (
                        <Link
                          to="/select-organization"
                          role="menuitem"
                          onClick={() => setProfileMenuPathname(null)}
                          className="group flex w-full items-center gap-3 rounded-[12px] px-3 py-2.5 text-[13.5px] font-medium text-[#111111] hover:bg-[#f7f7f5] transition-colors"
                        >
                          <LuBuilding2
                            className="h-[17px] w-[17px] text-[#595959] group-hover:text-[#111111] shrink-0 transition-colors"
                            aria-hidden="true"
                          />
                          <span>Organizations</span>
                        </Link>
                      )}

                      <button
                        type="button"
                        role="menuitem"
                        disabled={signingOut}
                        onClick={handleSignOut}
                        className="group flex w-full items-center gap-3 rounded-[12px] px-3 py-2.5 text-[13.5px] font-medium text-[#111111] hover:bg-[#f7f7f5] transition-colors cursor-pointer text-left disabled:opacity-50"
                      >
                        <LuLogOut
                          className="h-[17px] w-[17px] text-[#595959] group-hover:text-[#111111] shrink-0 transition-colors"
                          aria-hidden="true"
                        />
                        <span>{signingOut ? "Signing out..." : "Sign out"}</span>
                      </button>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
        </header>

        {/* Main Workspace Canvas */}
        <main
          ref={mainRef}
          id="main-content"
          tabIndex={-1}
          className="flex-1 w-full focus:outline-none"
        >
          <div className="max-w-[1360px] mx-auto px-4 sm:px-6 py-5">
            <div className="space-y-3 mb-4 empty:mb-0">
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
