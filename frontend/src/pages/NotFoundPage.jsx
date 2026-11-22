import { useEffect } from "react";
import { Link } from "react-router-dom";
import { FiArrowLeft } from "react-icons/fi";
import BrandMark from "../components/ui/BrandMark.jsx";
import Button from "../components/ui/Button.jsx";
import { useAuth } from "../hooks/useAuth.js";
import { useOrganization } from "../hooks/useOrganization.js";

function EditorialScooter404Illustration() {
  return (
    <svg
      viewBox="0 0 560 220"
      fill="none"
      aria-hidden="true"
      className="w-full max-w-[500px] mx-auto h-auto select-none pointer-events-none mt-4"
    >
      {/* Ground line */}
      <line
        x1="40"
        y1="202"
        x2="510"
        y2="202"
        stroke="#051F20"
        strokeWidth="1.5"
        strokeLinecap="round"
      />

      {/* Scooter Wheels */}
      <circle cx="118" cy="184" r="17" fill="#051F20" />
      <circle cx="118" cy="184" r="9" fill="#FFFFFF" />
      <circle cx="118" cy="184" r="3" fill="#051F20" />

      <circle cx="208" cy="184" r="17" fill="#051F20" />
      <circle cx="208" cy="184" r="9" fill="#FFFFFF" />
      <circle cx="208" cy="184" r="3" fill="#051F20" />

      {/* Classic Scooter Body (Image 12 style) */}
      <path
        d="M96 180C96 164 110 154 128 156L138 176H176C174 154 190 142 214 146C228 148 234 164 230 178H96Z"
        fill="#FFFFFF"
        stroke="#051F20"
        strokeWidth="1.8"
        strokeLinejoin="round"
      />
      {/* Scooter Front Shield & Handlebar */}
      <path
        d="M128 156L142 110L128 106M142 110L154 108"
        stroke="#051F20"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      {/* Scooter Seat */}
      <rect x="172" y="138" width="44" height="9" rx="4.5" fill="#051F20" />

      {/* Spotted Giraffe Rider with Helmet & Flying Scarf (Image 12 homage) */}
      <path
        d="M168 138L154 72L134 66C130 65 130 60 136 59L154 58L158 46C162 42 172 44 174 52L192 138H168Z"
        fill="#FFFFFF"
        stroke="#051F20"
        strokeWidth="1.75"
        strokeLinejoin="round"
      />
      {/* Giraffe spots */}
      <path d="M162 84L170 82L172 92L163 93Z" fill="#051F20" />
      <path d="M166 102L176 100L178 111L168 112Z" fill="#051F20" />
      <path d="M172 118L183 116L185 128L174 129Z" fill="#051F20" />
      {/* Aviator helmet & goggles */}
      <path
        d="M152 54C152 44 164 40 173 46C176 50 176 56 172 60H152V54Z"
        fill="#DAF1DE"
        stroke="#051F20"
        strokeWidth="1.6"
      />
      <circle cx="153" cy="54" r="4" fill="#051F20" />
      {/* Flying scarf */}
      <path
        d="M158 72C176 68 198 68 214 72L212 80C196 77 176 77 160 80Z"
        fill="#8EB69B"
        stroke="#051F20"
        strokeWidth="1.5"
      />
      {/* Rider legs & arms */}
      <path
        d="M162 112L144 110M176 138L156 154L162 174"
        stroke="#051F20"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />

      {/* Scooter Exhaust Wind Swirls */}
      <path
        d="M244 166C260 166 274 160 278 152C280 147 274 144 270 148C267 152 272 158 284 158"
        stroke="#051F20"
        strokeWidth="1.2"
        strokeLinecap="round"
      />
      <path
        d="M248 178C268 178 286 176 294 170C298 166 294 161 289 164"
        stroke="#051F20"
        strokeWidth="1.2"
        strokeLinecap="round"
      />

      {/* Chasing Recruiter Character on the Right */}
      {/* Head & flowing hair */}
      <circle cx="394" cy="126" r="8" fill="#FFFFFF" stroke="#051F20" strokeWidth="1.6" />
      <path
        d="M394 118C406 118 416 126 428 124C434 123 436 132 428 136C418 140 404 138 396 132Z"
        fill="#051F20"
      />
      {/* Waving arms & torso */}
      <path
        d="M384 138L362 142L356 138M388 134L380 108"
        stroke="#051F20"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M384 136L402 138L408 162L386 162Z"
        fill="#FFFFFF"
        stroke="#051F20"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
      {/* Running legs */}
      <path
        d="M388 162L376 184L382 196L392 174L406 182L424 184L424 176L408 172L404 162Z"
        fill="#051F20"
      />
    </svg>
  );
}

export default function NotFoundPage() {
  const { isAuthenticated, isPlatformAdmin } = useAuth();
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
    } else if (isPlatformAdmin) {
      destination = "/admin";
      label = "Open admin console";
    } else {
      destination = "/onboarding";
      label = "Go to onboarding";
    }
  }

  return (
    <div className="min-h-dvh bg-[#F4F6F3] flex items-center justify-center p-4 sm:p-8">
      <div className="w-full max-w-[1040px] rounded-[28px] bg-white border border-line/70 shadow-[0_24px_60px_-15px_rgba(5,31,32,0.1)] px-6 sm:px-12 py-8 sm:py-10 flex flex-col justify-between min-h-[560px]">
        {/* Minimalist Top Bar (Image 12 "Gireffe" Style) */}
        <header className="flex items-center justify-between gap-4">
          <Link to={destination} className="inline-flex items-center gap-2.5">
            <BrandMark size="sm" />
            <span className="font-display text-lg font-extrabold text-ink tracking-tight">
              Screener
            </span>
          </Link>

          <nav aria-label="Quick links" className="hidden sm:flex items-center gap-7 text-xs font-semibold text-ink-secondary">
            <Link to="/home" className="hover:text-ink transition-colors">
              Overview
            </Link>
            <Link to={destination} className="hover:text-ink transition-colors">
              Workspace
            </Link>
          </nav>
        </header>

        {/* Center "Oh noo!" Editorial 404 Block */}
        <main id="main-content" className="my-auto pt-8 pb-4 text-center">
          <p className="text-xs font-bold uppercase tracking-widest text-brand tabular-nums">
            Error 404
          </p>
          <h1 className="font-display text-5xl sm:text-6xl font-extrabold text-ink tracking-tight mt-2">
            Oh noo!
          </h1>
          <p className="text-xs sm:text-sm text-ink-secondary mt-3 max-w-md mx-auto leading-relaxed">
            You&apos;ve caught us at a bad time. The route you requested does not exist in this workspace.
          </p>

          <div className="mt-6">
            <Button as={Link} to={destination} size="md">
              <FiArrowLeft className="h-4 w-4" aria-hidden="true" />
              {label}
            </Button>
          </div>

          <EditorialScooter404Illustration />
        </main>
      </div>
    </div>
  );
}
