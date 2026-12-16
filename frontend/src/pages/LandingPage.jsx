import { useEffect } from "react";
import { Link } from "react-router-dom";
import HeroHalftoneCanvas from "../components/ui/HeroHalftoneCanvas.jsx";
import { useAuth } from "../hooks/useAuth.js";
import { useOrganization } from "../hooks/useOrganization.js";
import "../styles/landingHero.css";

const CAPABILITY_LOGOS = [
  {
    label: "Hybrid v2",
    d: "M3 15c0-7 5-12 14-12-1 9-6 14-13 13l-1 2-2-1z",
  },
  {
    label: "MiniLM-L6",
    d: "M10 1l8 4.5v9L10 19l-8-4.5v-9zM10 6l-4 2.3v4.4L10 15l4-2.3V8.3z",
  },
  {
    label: "spaCy NLP",
    d: "M1 5q4.5-3 9 0t9 0v3q-4.5 3-9 0t-9 0zm0 7q4.5-3 9 0t9 0v3q-4.5 3-9 0t-9 0z",
  },
  {
    label: "Redis RQ",
    d: "M10 1a9 9 0 110 18 9 9 0 010-18zm0 3a6 6 0 100 12 6 6 0 000-12zm0 3a3 3 0 110 6 3 3 0 010-6z",
  },
  {
    label: "Multi-Org",
    d: "M1 17L7 6l3 5 3-7 6 13z",
  },
  {
    label: "CSV Export",
    d: "M10 1l9 4-9 4-9-4zm-9 8l9 4 9-4v3l-9 4-9-4zm0 5l9 4 9-4v2l-9 4-9-4z",
  },
];

export default function LandingPage() {
  const { isAuthenticated } = useAuth();
  const { activeOrganization, hasOrganizations } = useOrganization();

  const workspaceDestination = isAuthenticated
    ? activeOrganization
      ? "/workspace"
      : hasOrganizations
        ? "/select-organization"
        : "/onboarding"
    : "/login";

  useEffect(() => {
    document.title = "Smart Resume Screener — Auditable Candidate Screening";
  }, []);

  return (
    <section className="kd-hero" aria-label="Smart Resume Screener overview">
      <HeroHalftoneCanvas variant="hero" className="kd-dots" />

      <header>
        <nav className="kd-nav" aria-label="Primary navigation">
          <Link className="kd-brand" to="/home">
            <svg
              width="16"
              height="18"
              viewBox="0 0 16 18"
              fill="currentColor"
              style={{ color: "#0f172a" }}
              aria-hidden="true"
            >
              <path d="M1 2h14v2.6H1zm0 5.7h10v2.6H1zm0 5.7h14v2.6H1z" />
            </svg>
            <span>Screener</span>
          </Link>

          <Link className="kd-nav-link" to="/workspace">
            Screening
          </Link>
          <Link className="kd-nav-link" to="/jobs">
            Jobs
          </Link>
          <Link className="kd-nav-link kd-nav-link--hide-sm" to="/invitations/accept">
            Invitations
          </Link>
          <Link className="kd-nav-link kd-nav-link--hide-sm" to="/register">
            Register
          </Link>

          <Link className="kd-signin" to={workspaceDestination}>
            {isAuthenticated ? "Workspace" : "Sign In"}
          </Link>
        </nav>
      </header>

      <main className="kd-copy">
        <h1 className="kd-h1">
          <span className="kd-h1-mute">Connecting</span>
          Human Talent.
        </h1>
        <p className="kd-sub">
          We&rsquo;re not replacing hiring judgment. We&rsquo;re building a
          clearer way to screen talent.
        </p>

        <div className="kd-cta">
          <Link
            className="kd-cta-btn"
            to={isAuthenticated ? workspaceDestination : "/register"}
          >
            {isAuthenticated ? "Open Workspace" : "Start Screening"}
          </Link>
        </div>
      </main>

      <footer className="kd-logos" aria-label="Core platform capabilities">
        {CAPABILITY_LOGOS.map((item) => (
          <span className="kd-logo-item" key={item.label}>
            <svg
              width="16"
              height="16"
              viewBox="0 0 20 20"
              fill="currentColor"
              aria-hidden="true"
            >
              <path d={item.d} />
            </svg>
            <span>{item.label}</span>
          </span>
        ))}
      </footer>
    </section>
  );
}
