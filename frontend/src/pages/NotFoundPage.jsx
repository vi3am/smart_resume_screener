import { useEffect } from "react";
import { Link } from "react-router-dom";
import { LuArrowLeft } from "react-icons/lu";
import BrandMark from "../components/ui/BrandMark.jsx";
import Button from "../components/ui/Button.jsx";
import DotMatrixBackdrop from "../components/ui/DotMatrixBackdrop.jsx";
import { useAuth } from "../hooks/useAuth.js";
import { useOrganization } from "../hooks/useOrganization.js";

export default function NotFoundPage() {
  const { isAuthenticated } = useAuth();
  const { activeOrganization, hasOrganizations } = useOrganization();

  useEffect(() => {
    document.title = "Page not found — Smart Resume Screener";
  }, []);

  let destination = "/login";
  let label = "Back to sign in";

  if (isAuthenticated) {
    if (activeOrganization) {
      destination = "/workspace";
      label = "Return to workspace";
    } else if (hasOrganizations) {
      destination = "/select-organization";
      label = "Choose an organization";
    } else {
      destination = "/onboarding";
      label = "Go to onboarding";
    }
  }

  return (
    <div className="min-h-dvh bg-[#f7f7f5] text-ink flex flex-col justify-between px-4 py-6 sm:px-10 sm:py-8 relative overflow-hidden">
      <DotMatrixBackdrop />

      <header className="w-full max-w-[1120px] mx-auto flex items-center justify-between gap-4 relative z-20">
        <Link to="/home" className="inline-flex items-center gap-2.5">
          <BrandMark size="sm" />
          <span className="font-semibold text-[15px] text-ink tracking-[-0.01em]">
            Screener
          </span>
        </Link>

        <nav aria-label="Quick links" className="flex items-center gap-5 sm:gap-7 text-[13.5px]">
          <Link to="/home" className="text-[#3a3a3a] hover:text-ink transition-colors">
            Overview
          </Link>
          <Link
            to={destination}
            className="inline-flex items-center justify-center rounded-full bg-[#111111] hover:bg-black px-5 py-2 text-xs font-medium text-white transition-[background-color,transform] duration-200 hover:-translate-y-px"
          >
            {isAuthenticated ? "Workspace" : "Sign in"}
          </Link>
        </nav>
      </header>

      <div className="w-full max-w-[1120px] mx-auto my-auto py-8 relative z-10 flex items-center justify-center">
        <main
          id="main-content"
          tabIndex={-1}
          className="w-full max-w-lg rounded-3xl bg-white/95 backdrop-blur-sm border border-line shadow-[0_24px_60px_-20px_rgba(17,17,17,0.09)] px-7 py-10 sm:px-12 sm:py-12 text-center focus:outline-none"
        >
          <p className="font-mono text-[11px] font-medium uppercase tracking-[0.16em] text-[#595959] tabular-nums">
            404 · Route unavailable
          </p>
          <h1 className="text-4xl sm:text-5xl font-medium text-ink tracking-[-0.035em] leading-[1.06] mt-3">
            <span className="block text-[#6b6b6b] font-normal">Error 404</span>
            Page not found.
          </h1>
          <p className="text-xs sm:text-sm text-[#595959] mt-3.5 max-w-sm mx-auto leading-relaxed">
            The route you requested does not exist or may have moved inside this workspace.
          </p>

          <div className="kd-glow-wrap mt-7">
            <Button
              as={Link}
              to={destination}
              size="lg"
              className="rounded-full! bg-[#111111]! hover:bg-black! hover:-translate-y-px border-transparent! text-white! font-medium px-5 shadow-none!"
            >
              <LuArrowLeft className="h-4 w-4" aria-hidden="true" />
              {label}
            </Button>
          </div>
        </main>
      </div>

      <footer className="w-full max-w-xl mx-auto text-center text-xs text-[#595959] relative z-20 pt-2">
        <span>Smart Resume Screener · Monochrome Workspace Architecture</span>
      </footer>
    </div>
  );
}
