import { useCallback, useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  FiArrowUpRight,
  FiBriefcase,
  FiCompass,
  FiCpu,
  FiGrid,
  FiInbox,
  FiLayers,
  FiLogOut,
  FiMenu,
  FiSearch,
  FiShield,
  FiSliders,
  FiUsers,
  FiX,
} from "react-icons/fi";
import { useAuth } from "../../hooks/useAuth.js";
import { useOrganization } from "../../hooks/useOrganization.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Badge from "../ui/Badge.jsx";
import BrandMark from "../ui/BrandMark.jsx";
import Button from "../ui/Button.jsx";
import OrganizationSwitcher from "./OrganizationSwitcher.jsx";

const ROUTE_TITLES = [
  { prefix: "/workspace", label: "Workspace overview" },
  { prefix: "/jobs", label: "Job postings" },
  { prefix: "/organization", label: "Organization management" },
  { prefix: "/onboarding", label: "Onboarding and access" },
  { prefix: "/select-organization", label: "Select organization" },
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
          `group relative flex items-center justify-between gap-2.5 min-h-10 rounded-xl px-3.5 py-2.5 text-sm transition-colors ${
            isActive
              ? "bg-[#0B2B26] text-white font-semibold shadow-xs"
              : "text-ink-muted font-medium hover:text-ink hover:bg-white/75"
          }`
        }
      >
        {({ isActive }) => (
          <>
            <span className="flex items-center gap-3 min-w-0">
              <Icon
                className={`h-[18px] w-[18px] shrink-0 transition-colors ${
                  isActive ? "text-[#DAF1DE]" : "text-ink-muted group-hover:text-ink"
                }`}
                aria-hidden="true"
              />
              <span className="truncate">{label}</span>
            </span>
            {badge && (
              <span
                className={`rounded-md px-1.5 py-0.5 text-[10px] font-bold tabular-nums ${
                  isActive
                    ? "bg-[#235347] text-[#DAF1DE]"
                    : "bg-[#DAF1DE] text-[#0B2B26]"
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

  function renderSidebarContent(idPrefix) {
    const isMobile = idPrefix === "mobile";
    const workspaceHeadingId = `${idPrefix}-nav-workspace`;
    const accessHeadingId = `${idPrefix}-nav-access`;
    const adminHeadingId = `${idPrefix}-nav-admin`;
    const generalHeadingId = `${idPrefix}-nav-general`;

    return (
      <div className="flex h-full flex-col bg-[#F6F7F6] rounded-none lg:rounded-[24px] overflow-hidden">
        <div className="pt-5 pb-3 px-5 flex items-center justify-between gap-2 shrink-0">
          <Link
            to={activeOrganization ? "/workspace" : hasOrganizations ? "/select-organization" : "/onboarding"}
            onClick={isMobile ? handleNavigateFromSidebar : undefined}
            className="inline-flex items-center gap-2.5 min-w-0 min-h-10 group"
          >
            <BrandMark size="md" />
            <span className="font-display text-lg font-bold text-ink tracking-tight truncate">
              Screener
            </span>
          </Link>
          {isMobile && (
            <button
              ref={closeButtonRef}
              type="button"
              onClick={() => closeMobileDrawer(true)}
              aria-label="Close navigation menu"
              className="lg:hidden min-h-10 min-w-10 -mr-1.5 inline-flex items-center justify-center rounded-full text-ink-muted hover:text-ink hover:bg-white transition-colors"
            >
              <FiX className="h-5 w-5" aria-hidden="true" />
            </button>
          )}
        </div>

        <div className="px-3.5 pb-2">
          <OrganizationSwitcher
            idPrefix={idPrefix}
            onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
          />
        </div>

        <nav
          className="flex-1 overflow-y-auto overscroll-contain px-3 pt-3 pb-4 space-y-5"
          aria-label="Primary navigation"
        >
          {activeOrganization && (
            <div role="group" aria-labelledby={workspaceHeadingId}>
              <p
                id={workspaceHeadingId}
                className="px-3.5 mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-ink-muted/80"
              >
                Menu
              </p>
              <ul className="space-y-0.5">
                <SidebarNavItem
                  to="/workspace"
                  icon={FiGrid}
                  label="Dashboard"
                  end
                  onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
                />
                <SidebarNavItem
                  to="/jobs"
                  icon={FiBriefcase}
                  label="Job postings"
                  badge="AI"
                  onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
                />
                <SidebarNavItem
                  to="/organization"
                  icon={FiUsers}
                  label="Team & roles"
                  onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
                />
              </ul>
            </div>
          )}

          <div role="group" aria-labelledby={accessHeadingId}>
            <p
              id={accessHeadingId}
              className="px-3.5 mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-ink-muted/80"
            >
              Workspaces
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

          {isPlatformAdmin && (
            <div role="group" aria-labelledby={adminHeadingId}>
              <p
                id={adminHeadingId}
                className="px-3.5 mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-ink-muted/80"
              >
                Platform Admin
              </p>
              <ul className="space-y-0.5">
                <SidebarNavItem
                  to="/admin"
                  icon={FiShield}
                  label="Admin console"
                  end
                  onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
                />
                <SidebarNavItem
                  to="/admin/requests"
                  icon={FiInbox}
                  label="Org requests"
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
          )}

          <div role="group" aria-labelledby={generalHeadingId}>
            <p
              id={generalHeadingId}
              className="px-3.5 mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-ink-muted/80"
            >
              General
            </p>
            <ul className="space-y-0.5">
              <li>
                <button
                  type="button"
                  disabled={signingOut}
                  onClick={handleSignOut}
                  className="w-full flex items-center gap-3 min-h-10 rounded-xl px-3.5 py-2 text-sm font-medium text-ink-muted hover:text-ink hover:bg-white/60 transition-colors"
                >
                  <FiLogOut className="h-[18px] w-[18px] shrink-0" aria-hidden="true" />
                  <span>{signingOut ? "Signing out..." : "Logout"}</span>
                </button>
              </li>
            </ul>
          </div>
        </nav>

        {/* Salleist / Donezo Bottom Dark Obsidian-Spruce AI Engine Card */}
        <div className="p-3.5 shrink-0">
          <div className="bento-dark-widget p-4 space-y-3">
            <div className="flex items-center justify-between">
              <span className="h-9 w-9 rounded-xl bg-white text-[#051F20] flex items-center justify-center shadow-2xs">
                <FiCpu className="h-4 w-4 text-[#163832]" aria-hidden="true" />
              </span>
              <span className="font-mono text-[10px] font-semibold text-[#DAF1DE] bg-white/10 px-2.5 py-0.5 rounded-full">
                hybrid_v2
              </span>
            </div>
            <div>
              <p className="font-display text-sm font-bold text-white leading-snug">
                AI Scoring Engine
              </p>
              <p className="text-[11px] text-[#8EB69B] mt-0.5 leading-relaxed">
                40% Skills · 30% Semantic · 20% Exp · 10% Edu
              </p>
            </div>
            <Link
              to={activeOrganization ? "/jobs" : "/onboarding"}
              onClick={isMobile ? handleNavigateFromSidebar : undefined}
              className="w-full inline-flex items-center justify-center gap-1.5 rounded-xl bg-white/14 hover:bg-white/22 border border-white/15 text-white py-2 px-3 text-xs font-semibold transition-colors"
            >
              <span>{activeOrganization ? "Screen Candidates" : "Get Started"}</span>
              <FiArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-dvh bg-white p-0 lg:p-3.5 flex gap-3.5">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-[var(--z-toast)] focus:rounded-full focus:bg-brand focus:px-4 focus:py-2.5 focus:text-sm focus:font-semibold focus:text-white focus:shadow-sm"
      >
        Skip to main content
      </a>

      {/* Desktop Floating Bento Sidebar */}
      <aside
        className="hidden lg:block w-[252px] shrink-0 sticky top-3.5 h-[calc(100dvh-1.75rem)]"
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
            className="drawer-panel-left relative z-10 w-[280px] max-w-[85vw] h-full shadow-[var(--shadow-drawer)]"
          >
            {renderSidebarContent("mobile")}
          </aside>
        </div>
      )}

      {/* Main Bento Right Column */}
      <div className="flex-1 min-w-0 flex flex-col gap-3.5">
        {/* Floating Rounded Topbar (Donezo Style) */}
        <header className="sticky top-0 lg:top-3.5 z-[var(--z-sticky)] rounded-none lg:rounded-[20px] bg-[#F6F7F6]/95 backdrop-blur-md px-4 sm:px-6 py-3 flex items-center justify-between gap-4 border-b lg:border-none border-line">
          <div className="flex items-center gap-3 min-w-0 flex-1">
            <button
              ref={menuTriggerRef}
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              aria-expanded={mobileOpen}
              className="lg:hidden min-h-10 min-w-10 -ml-1 inline-flex items-center justify-center rounded-full bg-white text-ink-secondary hover:text-ink shadow-2xs transition-colors"
            >
              <FiMenu className="h-4 w-4" aria-hidden="true" />
            </button>

            {/* Donezo Pill Search / Quick Command Bar */}
            {activeOrganization ? (
              <Link
                to="/jobs"
                className="group flex items-center justify-between gap-3 w-full max-w-xs sm:max-w-sm rounded-full bg-white px-4 py-2 text-xs text-ink-muted hover:text-ink shadow-2xs transition-colors"
                aria-label="Search job postings"
              >
                <span className="inline-flex items-center gap-2.5 truncate">
                  <FiSearch className="h-4 w-4 text-ink-muted group-hover:text-brand transition-colors shrink-0" aria-hidden="true" />
                  <span className="truncate">Search job postings...</span>
                </span>
                <span className="rounded-md bg-[#F6F7F6] px-2 py-0.5 font-mono text-[10px] font-semibold text-ink-secondary shrink-0">
                  ⌘F
                </span>
              </Link>
            ) : (
              <span className="font-display text-sm font-bold text-ink truncate">
                {pageTitle}
              </span>
            )}
          </div>

          <div className="flex items-center gap-2.5 sm:gap-3.5 shrink-0">
            <span role="status" aria-live="polite" className="text-xs font-medium text-brand">
              {isSwitching ? "Switching..." : ""}
            </span>

            {activeOrganization && activeRole && (
              <Badge variant="neutral" dot className="hidden md:inline-flex capitalize bg-white rounded-full px-3 py-1">
                {activeRole}
              </Badge>
            )}

            {isPlatformAdmin && (
              <Badge variant="brand" icon={FiShield} className="hidden md:inline-flex rounded-full px-3 py-1">
                Platform Admin
              </Badge>
            )}

            {/* Donezo User Profile Pill */}
            <div className="flex items-center gap-2.5 pl-1">
              <span
                className="h-10 w-10 rounded-full bg-brand-soft border-2 border-white text-brand font-display font-bold text-xs flex items-center justify-center shadow-2xs shrink-0"
                aria-hidden="true"
              >
                {getUserInitials(user)}
              </span>
              <div className="hidden sm:block min-w-0 max-w-[170px]">
                <p className="text-xs font-bold text-ink truncate">
                  {user?.full_name || user?.email}
                </p>
                <p className="text-[11px] text-ink-muted truncate">{user?.email}</p>
              </div>
            </div>
          </div>
        </header>

        {/* Main Rounded Bento Workspace Container */}
        <main
          ref={mainRef}
          id="main-content"
          tabIndex={-1}
          className="flex-1 w-full rounded-none lg:rounded-[24px] bg-[#F6F7F6] px-4 sm:px-6 lg:px-7 py-6 focus:outline-none"
        >
          <div className="max-w-[1220px] mx-auto">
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
