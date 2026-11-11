import { useState } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import {
  LuBuilding2,
  LuChevronDown,
  LuLayoutDashboard,
  LuLogOut,
  LuMenu,
  LuX,
} from "react-icons/lu";
import { useAuth } from "../hooks/useAuth";
import { useOrganization } from "../context/OrganizationContext";

function pageTitle(pathname) {
  if (pathname.startsWith("/organization")) return "Organization";
  if (pathname.endsWith("/results")) return "Scoring & shortlist";
  if (pathname.startsWith("/jobs/")) return "Role workspace";
  return "Workspace";
}

export default function AppShell({ children }) {
  const { logout } = useAuth();
  const {
    organizations,
    activeOrganizationId,
    activeOrganization,
    selectOrganization,
  } = useOrganization();
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();

  const signOut = () => {
    logout();
    navigate("/login", { replace: true });
  };
  const changeOrganization = (event) => {
    selectOrganization(event.target.value);
    setMobileNavOpen(false);
    navigate("/", { replace: true });
  };

  return (
    <div className="app-shell">
      <aside className={`workspace-sidebar${mobileNavOpen ? " is-open" : ""}`}>
        <div className="sidebar-brand-row">
          <Link className="brand" to="/" onClick={() => setMobileNavOpen(false)}>
            <span className="brand-mark">S</span>
            <span>Screener</span>
          </Link>
          <button
            className="icon-button sidebar-close"
            type="button"
            aria-label="Close navigation"
            onClick={() => setMobileNavOpen(false)}
          >
            <LuX aria-hidden="true" />
          </button>
        </div>

        <label className="sidebar-organization-label" htmlFor="active-organization">
          WORKSPACE
        </label>
        <div className="sidebar-organization">
          <span className="organization-monogram" aria-hidden="true">
            {(activeOrganization?.name || "S").slice(0, 1).toUpperCase()}
          </span>
          {organizations.length > 1 ? (
            <span className="organization-select-wrap">
              <select
                id="active-organization"
                value={activeOrganizationId}
                onChange={changeOrganization}
                aria-label="Active organization"
              >
                {organizations.map((organization) => (
                  <option key={organization.id} value={organization.id}>
                    {organization.name}
                  </option>
                ))}
              </select>
              <LuChevronDown aria-hidden="true" />
            </span>
          ) : (
            <span className="organization-name">{activeOrganization?.name || "Your workspace"}</span>
          )}
        </div>

        <p className="sidebar-section-label">RECRUITING</p>
        <nav className="sidebar-nav" aria-label="Main navigation">
          <NavLink
            to="/"
            end
            onClick={() => setMobileNavOpen(false)}
            className={({ isActive }) => `sidebar-link${isActive ? " active" : ""}`}
          >
            <LuLayoutDashboard aria-hidden="true" />
            <span>Workspace</span>
          </NavLink>
          <NavLink
            to="/organization"
            onClick={() => setMobileNavOpen(false)}
            className={({ isActive }) => `sidebar-link${isActive ? " active" : ""}`}
          >
            <LuBuilding2 aria-hidden="true" />
            <span>Organization</span>
          </NavLink>
        </nav>

        <div className="sidebar-spacer" />
        <div className="sidebar-trust-note">
          <span className="trust-icon" aria-hidden="true">✓</span>
          <div>
            <strong>Human-led review</strong>
            <p>Scores support shortlisting. You make the final decision.</p>
          </div>
        </div>
        <div className="sidebar-user-row">
          <span className="user-avatar" aria-hidden="true">{(activeOrganization?.role || "M").slice(0, 1).toUpperCase()}</span>
          <span className="user-role-block">
            <strong>{activeOrganization?.role || "Member"}</strong>
            <span>Organization access</span>
          </span>
          <button type="button" className="icon-button signout-icon" aria-label="Sign out" onClick={signOut}>
            <LuLogOut aria-hidden="true" />
          </button>
        </div>
      </aside>

      {mobileNavOpen && (
        <button
          className="sidebar-scrim"
          type="button"
          aria-label="Close navigation"
          onClick={() => setMobileNavOpen(false)}
        />
      )}

      <div className="workspace-main">
        <header className="workspace-topbar">
          <button
            className="icon-button mobile-menu-button"
            type="button"
            aria-label="Open navigation"
            aria-expanded={mobileNavOpen}
            onClick={() => setMobileNavOpen(true)}
          >
            <LuMenu aria-hidden="true" />
          </button>
          <div className="topbar-context">
            <span className="topbar-context-parent">Screener</span>
            <span className="topbar-context-divider">/</span>
            <span className="topbar-context-current">{pageTitle(location.pathname)}</span>
          </div>
          <div className="topbar-right">
            <span className={`role-badge role-${activeOrganization?.role || "viewer"}`}>
              {activeOrganization?.role || "member"}
            </span>
            <button type="button" className="button button-quiet topbar-signout" onClick={signOut}>
              Sign out <LuLogOut aria-hidden="true" />
            </button>
          </div>
        </header>
        <main className="page-content">{children}</main>
        <footer className="app-footer">
          <span>Screener</span>
          <span>Consistent criteria. Human decisions.</span>
        </footer>
      </div>
    </div>
  );
}
