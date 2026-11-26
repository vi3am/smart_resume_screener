import { Link } from "react-router-dom";
import AuthShowcasePanel from "../auth/AuthShowcasePanel.jsx";
import BrandMark from "../ui/BrandMark.jsx";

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
    <div className="min-h-dvh bg-[#f7f7f5] text-ink flex flex-col justify-between px-4 py-5 sm:px-8 sm:py-7">
      {/* Minimal Top Navigation */}
      <header className="w-full max-w-[1000px] mx-auto flex items-center justify-between gap-4">
        <Link to="/home" className="inline-flex items-center gap-2.5">
          <BrandMark size="sm" />
          <span className="font-semibold text-[15px] text-ink tracking-[-0.01em]">
            Screener
          </span>
        </Link>

        <nav className="flex items-center gap-5 sm:gap-6 text-[13.5px]" aria-label="Authentication navigation">
          <Link
            to="/home"
            className="text-ink-secondary hover:text-ink transition-colors"
          >
            Overview
          </Link>

          {topLinkTo && topLinkLabel && (
            <Link
              to={topLinkTo}
              state={topLinkState}
              className="inline-flex items-center justify-center rounded-full bg-[#111111] hover:bg-black px-5 py-2 text-xs font-medium text-white transition-[background-color,transform] duration-200 hover:-translate-y-px"
            >
              {topLinkLabel}
            </Link>
          )}
        </nav>
      </header>

      {/* Clean Split Auth Card */}
      <div className="w-full max-w-[1000px] mx-auto my-auto py-6 sm:py-8 flex items-center justify-center">
        <main
          id="main-content"
          tabIndex={-1}
          className="w-full rounded-[28px] bg-white border border-line shadow-[0_18px_48px_-24px_rgba(17,17,17,0.08)] grid grid-cols-1 lg:grid-cols-2 p-2.5 sm:p-3 min-h-[540px] focus:outline-none"
        >
          <div
            className={`flex flex-col justify-center px-5 py-7 sm:px-10 sm:py-9 lg:px-11 ${
              isRegister ? "lg:order-2" : "lg:order-1"
            }`}
          >
            <div className="w-full max-w-[360px] mx-auto">{children}</div>
          </div>

          <div
            className={`hidden lg:flex ${
              isRegister ? "lg:order-1" : "lg:order-2"
            }`}
          >
            <AuthShowcasePanel variant={variant} />
          </div>
        </main>
      </div>

      {/* Quiet Minimal Footer */}
      <footer className="w-full max-w-xl mx-auto text-center text-xs text-ink-muted pt-1">
        <span>
          Smart Resume Screener ·{" "}
          <span className="font-mono text-ink-secondary">hybrid_v2</span>
          {cleanFooter ? ` · ${cleanFooter}` : ""}
        </span>
      </footer>
    </div>
  );
}
