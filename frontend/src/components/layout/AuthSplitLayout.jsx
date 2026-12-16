import { Link } from "react-router-dom";
import HeroHalftoneCanvas from "../ui/HeroHalftoneCanvas.jsx";

export default function AuthSplitLayout({
  topLinkTo,
  topLinkState,
  topLinkLabel,
  footerText = "",
  variant = "login",
  children,
}) {
  const isRegister = variant === "register";
  const cleanFooter = typeof footerText === "string" ? footerText.trim() : "";

  return (
    <div className="relative min-h-dvh bg-[#f8fafc] text-ink font-sans antialiased flex flex-col justify-between overflow-x-hidden">
      <HeroHalftoneCanvas
        variant="auth"
        className="fixed inset-0 h-full w-full pointer-events-none"
      />

      {/* Hero-Matched Centered Top Navigation */}
      <header className="relative z-10 w-full px-4 pt-6 sm:px-6 sm:pt-9">
        <nav
          className="mx-auto flex flex-wrap items-center justify-center gap-x-5 gap-y-2.5 sm:gap-x-9 text-[13.5px]"
          aria-label="Authentication navigation"
        >
          <Link
            to="/home"
            className="inline-flex items-center gap-2 mr-1 sm:mr-2.5 font-semibold text-[15px] tracking-[-0.01em] text-ink whitespace-nowrap"
          >
            <svg
              width="16"
              height="18"
              viewBox="0 0 16 18"
              fill="currentColor"
              className="shrink-0 text-brand"
              aria-hidden="true"
            >
              <path d="M1 2h14v2.6H1zm0 5.7h10v2.6H1zm0 5.7h14v2.6H1z" />
            </svg>
            <span>Screener</span>
          </Link>

          <Link
            to="/home"
            className="text-ink-muted hover:text-ink font-normal transition-colors whitespace-nowrap"
          >
            Home
          </Link>
          <Link
            to="/workspace"
            className="text-ink-muted hover:text-ink font-normal transition-colors whitespace-nowrap"
          >
            Screening
          </Link>
          <Link
            to="/jobs"
            className="hidden sm:inline text-ink-muted hover:text-ink font-normal transition-colors whitespace-nowrap"
          >
            Jobs
          </Link>

          {topLinkTo && topLinkLabel && (
            <Link
              to={topLinkTo}
              state={topLinkState}
              className="inline-flex items-center justify-center rounded-full bg-[#0f172a] hover:bg-[#1e293b] hover:shadow-[0_8px_20px_-4px_rgba(15,23,42,0.28)] hover:-translate-y-px px-[21px] py-[10px] text-[13.5px] font-semibold leading-none text-white transition-all whitespace-nowrap sm:ml-2"
            >
              {topLinkLabel}
            </Link>
          )}
        </nav>
      </header>

      {/* Center Stage: Floating Glass-White Card Framed by Reaching Halftone Hands */}
      <div className="relative z-10 w-full mx-auto my-auto px-4 py-6 sm:py-8 flex items-center justify-center">
        <main
          id="main-content"
          tabIndex={-1}
          className="w-full max-w-[420px] rounded-[24px] bg-white/95 backdrop-blur-xl border border-line shadow-[0_24px_64px_-24px_rgba(15,23,42,0.14)] px-6 py-7 sm:px-8 sm:py-8 focus:outline-none"
        >
          {children}
        </main>
      </div>

      {/* Hero-Matched Monochrome Capability Strip Footer */}
      <footer className="relative z-10 w-full max-w-[880px] mx-auto px-4 pb-5 pt-2 sm:pb-7">
        <div className="flex flex-wrap items-center justify-center gap-x-6 gap-y-2 sm:gap-x-10 text-[12px] font-medium tracking-[-0.01em] text-ink-muted">
          <span className="inline-flex items-center gap-1.5 select-none">
            <svg width="14" height="14" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
              <path d="M1 17L7 6l3 5 3-7 6 13z" />
            </svg>
            <span>Smart Resume Screener</span>
          </span>

          <span className="inline-flex items-center gap-1.5 select-none">
            <svg width="14" height="14" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
              <path d="M3 15c0-7 5-12 14-12-1 9-6 14-13 13l-1 2-2-1z" />
            </svg>
            <span className="font-mono text-brand font-semibold">hybrid_v2</span>
          </span>

          <span className="inline-flex items-center gap-1.5 select-none">
            <svg width="14" height="14" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
              <path d="M10 1l8 4.5v9L10 19l-8-4.5v-9zM10 6l-4 2.3v4.4L10 15l4-2.3V8.3z" />
            </svg>
            <span>{isRegister ? "Role Workspaces" : "84% match preview"}</span>
          </span>

          {cleanFooter && (
            <span className="inline-flex items-center gap-1.5 select-none">
              <span>{cleanFooter}</span>
            </span>
          )}
        </div>
      </footer>
    </div>
  );
}
