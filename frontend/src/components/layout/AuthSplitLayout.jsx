import { Link } from "react-router-dom";
import { FiArrowRight, FiGlobe } from "react-icons/fi";
import BrandMark from "../ui/BrandMark.jsx";

function LeftEditorialIllustration() {
  return (
    <svg
      viewBox="0 0 280 340"
      fill="none"
      aria-hidden="true"
      className="w-full max-w-[260px] h-auto select-none pointer-events-none"
    >
      {/* Hand-drawn squiggly loop */}
      <path
        d="M25 88C45 88 52 62 66 62C78 62 72 95 92 95C110 95 116 66 130 66C142 66 138 92 162 88"
        stroke="#0B2B26"
        strokeWidth="1.35"
        strokeLinecap="round"
      />
      <circle cx="176" cy="54" r="3" stroke="#0B2B26" strokeWidth="1.2" />
      <circle cx="235" cy="182" r="4.5" stroke="#0B2B26" strokeWidth="1.2" />

      {/* Floating wireframe message card */}
      <rect
        x="48"
        y="124"
        width="88"
        height="58"
        rx="4"
        fill="#FFFFFF"
        stroke="#0B2B26"
        strokeWidth="1.35"
      />
      <line x1="64" y1="146" x2="118" y2="146" stroke="#0B2B26" strokeWidth="1.35" strokeLinecap="round" />
      <line x1="64" y1="160" x2="104" y2="160" stroke="#0B2B26" strokeWidth="1.35" strokeLinecap="round" />

      {/* Polka-dotted mint pillar block */}
      <rect x="44" y="218" width="62" height="106" fill="#8EB69B" fillOpacity="0.45" />
      {[
        [56, 232],
        [82, 228],
        [68, 248],
        [92, 246],
        [54, 266],
        [78, 268],
        [94, 282],
        [62, 288],
        [80, 304],
        [56, 312],
      ].map(([cx, cy], idx) => (
        <circle key={idx} cx={cx} cy={cy} r="3.2" fill="#0B2B26" />
      ))}

      {/* White square card with upward growth arrow */}
      <rect
        x="116"
        y="250"
        width="56"
        height="74"
        fill="#FFFFFF"
        stroke="#0B2B26"
        strokeWidth="1.35"
      />
      <path
        d="M134 306C140 294 148 282 152 266M152 266L145 272M152 266L158 273"
        stroke="#0B2B26"
        strokeWidth="1.35"
        strokeLinecap="round"
        strokeLinejoin="round"
      />

      {/* Horizon baseline */}
      <line x1="8" y1="324" x2="276" y2="324" stroke="#0B2B26" strokeWidth="1.2" opacity="0.35" />
    </svg>
  );
}

function RightEditorialIllustration() {
  return (
    <svg
      viewBox="0 0 300 340"
      fill="none"
      aria-hidden="true"
      className="w-full max-w-[275px] h-auto select-none pointer-events-none"
    >
      {/* Floating wireframe card on top left */}
      <rect
        x="24"
        y="102"
        width="54"
        height="36"
        rx="3"
        fill="#FFFFFF"
        stroke="#0B2B26"
        strokeWidth="1.3"
      />
      <line x1="34" y1="116" x2="66" y2="116" stroke="#0B2B26" strokeWidth="1.3" strokeLinecap="round" />
      <line x1="34" y1="126" x2="58" y2="126" stroke="#0B2B26" strokeWidth="1.3" strokeLinecap="round" />

      {/* Hand-drawn squiggly loop on top right */}
      <path
        d="M196 122C210 122 214 102 226 102C236 102 232 126 248 126C260 126 264 108 278 108"
        stroke="#0B2B26"
        strokeWidth="1.3"
        strokeLinecap="round"
      />
      <circle cx="268" cy="84" r="2.8" stroke="#0B2B26" strokeWidth="1.2" />

      {/* Polka-dotted mint pillar block on right */}
      <rect x="192" y="226" width="56" height="98" fill="#8EB69B" fillOpacity="0.45" />
      {[
        [204, 240],
        [228, 236],
        [216, 256],
        [236, 260],
        [204, 274],
        [224, 280],
        [238, 296],
        [208, 302],
        [226, 314],
      ].map(([cx, cy], idx) => (
        <circle key={idx} cx={cx} cy={cy} r="3.2" fill="#0B2B26" />
      ))}

      {/* White geometric seat cube */}
      <rect
        x="104"
        y="214"
        width="74"
        height="110"
        fill="#FFFFFF"
        stroke="#0B2B26"
        strokeWidth="1.35"
      />

      {/* Minimalist recruiter character working on laptop */}
      {/* Head & hair */}
      <path
        d="M136 120C146 116 156 124 162 134C168 144 178 144 184 150C174 156 158 154 148 146Z"
        fill="#051F20"
      />
      <circle cx="133" cy="129" r="10" fill="#FFFFFF" stroke="#0B2B26" strokeWidth="1.35" />
      <path d="M124 125C126 117 136 115 142 122C136 124 128 126 124 125Z" fill="#051F20" />

      {/* Torso */}
      <path
        d="M124 145L154 143L164 192L118 192L124 145Z"
        fill="#051F20"
      />

      {/* Arms & Mint Laptop */}
      <path
        d="M124 154L102 176L122 182"
        stroke="#0B2B26"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M82 156L95 186H122L118 182H97L86 154L82 156Z"
        fill="#8EB69B"
        stroke="#0B2B26"
        strokeWidth="1.2"
        strokeLinejoin="round"
      />

      {/* Seated legs & shoes */}
      <path
        d="M118 192H160C164 204 156 214 140 214H106L92 260L78 256L96 196C98 192 106 192 118 192Z"
        fill="#FFFFFF"
        stroke="#0B2B26"
        strokeWidth="1.35"
        strokeLinejoin="round"
      />
      <path
        d="M118 206L114 268L102 268L104 210"
        fill="#FFFFFF"
        stroke="#0B2B26"
        strokeWidth="1.35"
        strokeLinejoin="round"
      />
      {/* Left shoe */}
      <path d="M76 256L62 264L68 272L84 262Z" fill="#051F20" />
      {/* Right shoe */}
      <path d="M102 268L92 280L100 286L114 272Z" fill="#051F20" />

      {/* Horizon baseline */}
      <line x1="4" y1="324" x2="292" y2="324" stroke="#0B2B26" strokeWidth="1.2" opacity="0.35" />
    </svg>
  );
}

export default function AuthSplitLayout({
  topLinkTo,
  topLinkState,
  topLinkLabel,
  footerText,
  children,
}) {
  return (
    <div className="min-h-dvh bg-[#F4F6F3] text-ink flex flex-col justify-between px-4 py-6 sm:px-10 sm:py-8 relative overflow-hidden">
      {/* Top Bar (Image 11 "Razor" Style) */}
      <header className="w-full max-w-[1220px] mx-auto flex items-start sm:items-center justify-between gap-4 relative z-20">
        <div className="space-y-1.5">
          <Link to="/home" className="inline-flex items-center gap-2.5 group">
            <BrandMark size="sm" />
            <span className="font-display text-lg font-extrabold text-ink tracking-tight">
              Screener
            </span>
          </Link>
          <div className="pt-1 border-t border-ink/20 flex items-center gap-3 text-[11px] text-ink-secondary">
            <span>hybrid_v2@screener.ai</span>
            <FiArrowRight className="h-3 w-3 text-ink-muted" aria-hidden="true" />
          </div>
        </div>

        <div className="flex items-center gap-3 sm:gap-5">
          <span
            className="hidden sm:inline-flex h-8 w-8 items-center justify-center rounded-full text-ink-secondary"
            aria-hidden="true"
          >
            <FiGlobe className="h-4 w-4" />
          </span>

          {topLinkTo && topLinkLabel && (
            <Link
              to={topLinkTo}
              state={topLinkState}
              className="text-xs sm:text-sm font-semibold text-ink hover:text-brand transition-colors"
            >
              {topLinkLabel}
            </Link>
          )}

          <Link
            to="/home"
            className="inline-flex items-center justify-center rounded-xl bg-[#DAF1DE] hover:bg-[#8EB69B]/55 border border-[#8EB69B] px-4 py-2 text-xs font-bold text-[#051F20] transition-colors shadow-2xs"
          >
            Explore Platform
          </Link>
        </div>
      </header>

      {/* Center Stage: Flanking Editorial Line-Art + Centered Floating White Auth Card */}
      <div className="w-full max-w-[1140px] mx-auto my-auto py-6 relative flex items-center justify-center">
        {/* Left Editorial Illustration (Desktop) */}
        <div className="hidden lg:flex flex-1 justify-end pr-6 -mb-14">
          <LeftEditorialIllustration />
        </div>

        {/* Centered Floating Auth Card */}
        <main
          id="main-content"
          tabIndex={-1}
          className="w-full max-w-[440px] shrink-0 relative z-10 focus:outline-none"
        >
          {children}
        </main>

        {/* Right Editorial Illustration (Desktop) */}
        <div className="hidden lg:flex flex-1 justify-start pl-4 -mb-14">
          <RightEditorialIllustration />
        </div>
      </div>

      {/* Bottom Centered Copyright / Info Bar */}
      <footer className="w-full max-w-xl mx-auto text-center text-xs text-ink-secondary relative z-20 pt-2">
        <span>Smart Resume Screener · {footerText}</span>
      </footer>
    </div>
  );
}
