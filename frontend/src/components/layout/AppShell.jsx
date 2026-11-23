import { useCallback, useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  FiBriefcase,
  FiCompass,
  FiGrid,
  FiInbox,
  FiLayers,
  FiLogOut,
  FiMenu,
  FiShield,
  FiSliders,
  FiUsers,
  FiX,
} from "react-icons/fi";
import { useAuth } from "../../hooks/useAuth.js";
import { useOrganization } from "../../hooks/useOrganization.js";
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
          `group relative flex items-center justify-between gap-2.5 min-h-9.5 rounded-full px-3.5 py-2 text-sm transition-colors ${
            isActive
              ? "bg-[#111111] text-white font-medium shadow-2xs"
              : "text-ink-secondary font-medium hover:text-ink hover:bg-surface-subtle"
          }`
        }
      >
        {({ isActive }) => (
          <>
            <span className="flex items-center gap-2.5 min-w-0">
              <Icon
                className={`h-4 w-4 shrink-0 transition-colors ${
                  isActive ? "text-white" : "text-ink-muted group-hover:text-ink"
                }`}
                aria-hidden="true"
              />
              <span className="truncate">{label}</span>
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
    const supportHeadingId = `${idPrefix}-nav-support`;

    return (
      <div className="flex h-full flex-col bg-white overflow-hidden">
        <div className="h-16 px-5 border-b border-line flex items-center justify-between gap-2 shrink-0">
          <Link
            to={activeOrganization ? "/workspace" : hasOrganizations ? "/select-organization" : "/onboarding"}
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

        <div className="px-3.5 pt-3.5 pb-2">
          <OrganizationSwitcher
            idPrefix={idPrefix}
            onNavigate={isMobile ? handleNavigateFromSidebar : undefined}
          />
        </div>

        <nav
          className="flex-1 overflow-y-auto overscroll-contain px-3.5 py-3 space-y-5"
          aria-label="Primary navigation"
        >
          {activeOrganization && (
            <div role="group" aria-labelledby={workspaceHeadingId}>
              <p
                id={workspaceHeadingId}
                className="px-3 mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-ink-muted/80"
              >
                Main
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
              className="px-3 mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-ink-muted/80"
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
                className="px-3 mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-ink-muted/80"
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

          <div role="group" aria-labelledby={supportHeadingId}>
            <p
              id={supportHeadingId}
              className="px-3 mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-ink-muted/80"
            >
              Support
            </p>
            <ul className="space-y-0.5">
              <li>
                <button
                  type="button"
                  disabled={signingOut}
                  onClick={handleSignOut}
                  className="w-full flex items-center gap-2.5 min-h-9.5 rounded-lg px-3 py-2 text-sm font-medium text-ink-muted hover:text-ink hover:bg-surface-hover transition-colors"
                >
                  <FiLogOut className="h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>{signingOut ? "Signing out..." : "Logout"}</span>
                </button>
              </li>
            </ul>
          </div>
        </nav>

        {/* Compact Monochrome Scoring Engine Card */}
        <div className="p-3.5 border-t border-line shrink-0">
          <div
            className="rounded-2xl border border-line bg-white overflow-hidden shadow-2xs"
            title="hybrid_v2: 40% Skills, 30% Semantic, 20% Experience, 10% Education"
          >
            <div className="kd-spectrum-line" aria-hidden="true" />
            <div className="p-3.5 space-y-2.5">
              <div className="flex items-center justify-between gap-2 text-xs">
                <span className="font-semibold text-ink">Scoring Engine</span>
                <span className="rounded-full bg-surface-subtle border border-line px-2 py-0.5 font-mono text-[10px] font-semibold text-ink tabular-nums">
                  hybrid_v2
                </span>
              </div>
              <div
                className="h-1.5 w-full rounded-full bg-surface-subtle overflow-hidden flex gap-0.5"
                aria-hidden="true"
              >
                <div className="h-full bg-[#111111]" style={{ width: "40%" }} />
                <div className="h-full bg-[#4a4a47]" style={{ width: "30%" }} />
                <div className="h-full bg-[#8a8a85]" style={{ width: "20%" }} />
                <div className="h-full bg-[#c8c8c2]" style={{ width: "10%" }} />
              </div>
              <p className="font-mono text-[10px] text-ink-muted tabular-nums">
                40% Skills · 30% Semantic · 20% Exp · 10% Edu
              </p>
            </div>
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
        {/* Sticky Translucent Off-White Topbar */}
        <header className="sticky top-0 z-[var(--z-sticky)] h-16 bg-[#f7f7f5]/85 backdrop-blur-md border-b border-line px-4 sm:px-6 lg:px-8 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0 flex-1">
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
          </div>

          <div className="flex items-center gap-2.5 sm:gap-3 shrink-0">
            <span role="status" aria-live="polite" className="text-xs font-medium text-ink">
              {isSwitching ? "Switching..." : ""}
            </span>

            {/* Monochrome Obsidian User Avatar */}
            <div className="flex items-center gap-2.5 pl-1">
              <span
                className="h-9 w-9 rounded-full bg-[#111111] text-white font-display font-semibold text-xs flex items-center justify-center shrink-0"
                aria-hidden="true"
              >
                {getUserInitials(user)}
              </span>
              <div className="hidden sm:block min-w-0 max-w-[180px]">
                <p className="text-xs font-semibold text-ink truncate">
                  {user?.full_name || user?.email}
                </p>
                <p className="text-[11px] text-ink-muted truncate capitalize">
                  {user?.full_name ? user?.email : activeRole || "Member"}
                </p>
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
