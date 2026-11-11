import { Link, NavLink, useNavigate } from "react-router-dom";
import { useAuth } from "../hooks/useAuth";
import { useOrganization } from "../context/OrganizationContext";

export default function AppShell({ children }) {
  const { logout } = useAuth();
  const {
    organizations,
    activeOrganizationId,
    activeOrganization,
    selectOrganization,
  } = useOrganization();
  const navigate = useNavigate();
  const signOut = () => {
    logout();
    navigate("/login", { replace: true });
  };
  const changeOrganization = (event) => {
    selectOrganization(event.target.value);
    window.location.assign("/");
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <Link className="brand" to="/"><span className="brand-mark">S</span><span>Screener</span></Link>
          <nav className="top-nav" aria-label="Main navigation"><NavLink to="/" end className={({ isActive }) => isActive ? "nav-link active" : "nav-link"}><span className="nav-symbol">▦</span> Workspace</NavLink><NavLink to="/organization" className={({ isActive }) => isActive ? "nav-link active" : "nav-link"}>Organization</NavLink></nav>
          <div className="topbar-actions">
            {organizations.length > 1 ? <select className="organization-switcher" aria-label="Active organization" value={activeOrganizationId} onChange={changeOrganization}>{organizations.map((organization) => <option key={organization.id} value={organization.id}>{organization.name}</option>)}</select> : <span className="workspace-label">{activeOrganization?.name || "Organization"}</span>}
            <span className="role-badge">{activeOrganization?.role || "member"}</span>
            <span className="topbar-divider" /><button className="button button-quiet signout-button" onClick={signOut}>Sign out <span aria-hidden="true">↗</span></button>
          </div>
        </div>
      </header>
      <main className="page-content">{children}</main>
      <footer className="app-footer"><span>Screener</span><span>Thoughtful hiring starts with a clearer view.</span></footer>
    </div>
  );
}
