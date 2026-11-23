import { Link } from "react-router-dom";
import BrandMark from "../ui/BrandMark.jsx";
import DotMatrixBackdrop from "../ui/DotMatrixBackdrop.jsx";

export default function AuthSplitLayout({
  topLinkTo,
  topLinkState,
  topLinkLabel,
  footerText,
  children,
}) {
  return (
    <div className="min-h-dvh bg-[#f7f7f5] text-ink flex flex-col justify-between px-4 py-6 sm:px-10 sm:py-8 relative overflow-hidden">
      <DotMatrixBackdrop />

      {/* Kindred Studio Top Navigation */}
      <header className="w-full max-w-[1120px] mx-auto flex items-center justify-between gap-4 relative z-20">
        <Link to="/home" className="inline-flex items-center gap-2.5 group">
          <BrandMark size="sm" />
          <span className="font-semibold text-[15px] text-ink tracking-[-0.01em]">
            Screener
          </span>
        </Link>

        <nav className="flex items-center gap-5 sm:gap-7 text-[13.5px]" aria-label="Authentication navigation">
          <Link
            to="/home"
            className="text-[#3a3a3a] hover:text-ink transition-colors font-normal"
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

      {/* Centered Floating Auth Card over Dot-Matrix Waves */}
      <div className="w-full max-w-[1120px] mx-auto my-auto py-8 relative z-10 flex items-center justify-center">
        <main
          id="main-content"
          tabIndex={-1}
          className="w-full max-w-[440px] shrink-0 relative z-10 focus:outline-none"
        >
          {children}
        </main>
      </div>

      {/* Minimal Monochrome Footer */}
      <footer className="w-full max-w-xl mx-auto text-center text-xs text-[#7b7b7b] relative z-20 pt-2">
        <span>
          Smart Resume Screener ·{" "}
          <span className="font-mono text-[#52524e]">hybrid_v2</span> · {footerText}
        </span>
      </footer>
    </div>
  );
}
