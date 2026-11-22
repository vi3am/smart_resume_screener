import { useEffect } from "react";
import { Link } from "react-router-dom";
import {
  FiArrowRight,
  FiAward,
  FiBriefcase,
  FiCheckCircle,
  FiCpu,
  FiFileText,
  FiLayers,
  FiShield,
  FiSliders,
} from "react-icons/fi";
import { useAuth } from "../hooks/useAuth.js";
import { useOrganization } from "../hooks/useOrganization.js";
import BrandMark from "../components/ui/BrandMark.jsx";

const METHODOLOGY_ITEMS = [
  {
    num: "01",
    title: "Required Skills Matching (40% Weight)",
    description:
      "Deterministic skill dictionary extraction across PDF and DOCX resumes with manual recruiter skill review, normalization, and override controls.",
    icon: FiSliders,
  },
  {
    num: "02",
    title: "Semantic Embedding Similarity (30% Weight)",
    description:
      "Contextual role-to-resume alignment computed via sentence-transformers/all-MiniLM-L6-v2 vector embeddings across job descriptions and candidate text.",
    icon: FiCpu,
  },
  {
    num: "03",
    title: "Experience Threshold Alignment (20% Weight)",
    description:
      "Extracted candidate years of experience benchmarked against each job posting's minimum tenure requirement with transparent evidence comparison.",
    icon: FiBriefcase,
  },
  {
    num: "04",
    title: "Academic Qualification Baseline (10% Weight)",
    description:
      "Structured degree hierarchy evaluation (Associate, Bachelor's, Master's, Doctorate) with explicit tracking for in-progress degrees.",
    icon: FiAward,
  },
];

const STACK_CAPABILITIES = [
  { label: "SCORING ENGINE", value: "hybrid_v2 (4-Component)" },
  { label: "SEMANTIC MODEL", value: "all-MiniLM-L6-v2" },
  { label: "BATCH QUEUE", value: "Redis + RQ Async Workers" },
  { label: "ACCESS CONTROL", value: "Multi-Org RBAC + JWT" },
  { label: "DECISION EXPORT", value: "Sanitized Shortlist CSV" },
];

function Crosshair({ position = "top-left" }) {
  const posClass = {
    "top-left": "-top-[6px] -left-[6px]",
    "top-right": "-top-[6px] -right-[6px]",
    "bottom-left": "-bottom-[6px] -left-[6px]",
    "bottom-right": "-bottom-[6px] -right-[6px]",
  }[position];

  return (
    <span
      aria-hidden="true"
      className={`pointer-events-none absolute z-20 h-[11px] w-[11px] flex items-center justify-center text-ink select-none ${posClass}`}
    >
      <svg viewBox="0 0 11 11" className="h-[11px] w-[11px]" fill="none">
        <path d="M5.5 0V11M0 5.5H11" stroke="currentColor" strokeWidth="1.25" />
      </svg>
    </span>
  );
}

function HalftoneMountainBackdrop() {
  // Generates a deterministic Guardbase-style halftone dot-matrix mountain ridge SVG
  const cols = 56;
  const rows = 24;
  const dots = [];

  for (let col = 0; col < cols; col += 1) {
    const xNorm = col / (cols - 1);
    // Two overlapping mountain peaks rising toward the right
    const peak1 = Math.max(0, 1 - Math.abs(xNorm - 0.58) * 3.1) * 0.68;
    const peak2 = Math.max(0, 1 - Math.abs(xNorm - 0.88) * 2.2) * 0.92;
    const ridge = Math.max(peak1, peak2, xNorm * 0.42);

    for (let row = 0; row < rows; row += 1) {
      const yFromBottom = (rows - 1 - row) / (rows - 1);
      if (yFromBottom <= ridge) {
        const depth = ridge - yFromBottom;
        const isDeep = xNorm > 0.72 && depth > 0.18;
        const isMid = depth > 0.08;
        dots.push({
          key: `${col}-${row}`,
          cx: col * 10 + 5,
          cy: row * 9 + 5,
          r: isDeep ? 3.2 : isMid ? 2.1 : 1.35,
          fill: isDeep ? "#186343" : isMid ? "#56B886" : "#A8D8BE",
          opacity: isDeep ? 0.9 : isMid ? 0.65 : 0.42,
        });
      }
    }
  }

  return (
    <svg
      viewBox="0 0 560 220"
      fill="none"
      aria-hidden="true"
      className="pointer-events-none w-full h-auto max-h-[260px] object-cover object-right-bottom select-none"
    >
      {dots.map((dot) => (
        <circle
          key={dot.key}
          cx={dot.cx}
          cy={dot.cy}
          r={dot.r}
          fill={dot.fill}
          fillOpacity={dot.opacity}
        />
      ))}
    </svg>
  );
}

export default function LandingPage() {
  const { isAuthenticated, isPlatformAdmin } = useAuth();
  const { activeOrganization, hasOrganizations } = useOrganization();

  useEffect(() => {
    document.title = "Smart Resume Screener — Auditable AI Candidate Screening";
  }, []);

  const workspaceDestination = isAuthenticated
    ? activeOrganization
      ? "/workspace"
      : hasOrganizations
        ? "/select-organization"
        : isPlatformAdmin
          ? "/admin"
          : "/onboarding"
    : "/login";

  return (
    <div className="min-h-dvh bg-surface text-ink flex flex-col">
      {/* Top Architectural Navigation Bar */}
      <header className="sticky top-0 z-[var(--z-sticky)] bg-surface/95 backdrop-blur-md border-b border-line">
        <div className="max-w-[1240px] mx-auto px-4 sm:px-8 h-16 flex items-center justify-between gap-4">
          <Link to="/" className="inline-flex items-center gap-2.5 group">
            <BrandMark size="md" />
            <span className="font-display text-base font-bold tracking-tight text-ink">
              Smart Resume Screener
            </span>
          </Link>

          <nav aria-label="Landing sections" className="hidden md:flex items-center gap-7 text-xs font-semibold text-ink-secondary">
            <a href="#methodology" className="hover:text-brand transition-colors">
              Methodology
            </a>
            <a href="#scoring-preview" className="hover:text-brand transition-colors">
              Scoring Engine
            </a>
            <a href="#workflow" className="hover:text-brand transition-colors">
              Pipeline
            </a>
          </nav>

          <div className="flex items-center gap-2.5">
            {!isAuthenticated && (
              <Link
                to="/login"
                className="hidden sm:inline-flex items-center min-h-9.5 px-3.5 py-1.5 font-mono text-xs font-semibold uppercase tracking-wider text-ink-secondary hover:text-ink transition-colors"
              >
                Sign in
              </Link>
            )}
            <Link
              to={workspaceDestination}
              className="inline-flex items-center gap-2 min-h-9.5 px-4 py-2 rounded-[3px] bg-brand hover:bg-brand-hover text-white font-mono text-xs font-semibold uppercase tracking-wider transition-colors shadow-2xs"
            >
              <span>{isAuthenticated ? "Open Workspace" : "Launch Workspace"}</span>
              <FiArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </div>
        </div>
      </header>

      {/* Main Architectural Grid Container with Diagonal Hatch Gutters */}
      <div className="flex-1 grid grid-cols-1 lg:grid-cols-[1fr_minmax(0,1160px)_1fr]">
        {/* Left Blueprint Hatch Gutter */}
        <div className="hidden lg:block arch-hatch-gutter border-r border-line" aria-hidden="true" />

        {/* Framed Center Architectural Column */}
        <main id="main-content" className="bg-surface flex flex-col">
          {/* BAND 1: Guardbase-Style Dual-Tone Hero Section */}
          <section className="relative border-b border-line overflow-hidden pt-10 sm:pt-16 pb-0">
            <Crosshair position="bottom-left" />
            <Crosshair position="bottom-right" />

            <div className="px-6 sm:px-12 lg:px-14">
              <p className="section-kicker mb-5">
                HYBRID_V2 TALENT INTELLIGENCE
              </p>

              <h1 className="font-display text-4xl sm:text-6xl lg:text-[64px] font-bold tracking-[-0.035em] leading-[1.06] text-ink max-w-4xl">
                Candidate screening{" "}
                <span className="text-brand-periwinkle">deserves the same</span>{" "}
                rigor{" "}
                <span className="text-brand-periwinkle">as software.</span>
              </h1>

              <p className="mt-6 text-sm sm:text-base text-ink-secondary max-w-xl leading-relaxed">
                Structure role criteria, extract PDF and DOCX batches asynchronously, and audit every candidate&apos;s four-component score breakdown before exporting your shortlist.
              </p>

              <div className="mt-7 flex flex-wrap items-center gap-3.5 relative z-10">
                <Link
                  to={workspaceDestination}
                  className="inline-flex items-center gap-2.5 min-h-11 px-6 py-2.5 rounded-[3px] bg-brand hover:bg-brand-hover text-white font-mono text-xs font-semibold uppercase tracking-wider transition-colors shadow-xs"
                >
                  <span>{isAuthenticated ? "Enter Workspace" : "Open Workspace"}</span>
                  <FiArrowRight className="h-4 w-4" aria-hidden="true" />
                </Link>

                <Link
                  to={isAuthenticated ? "/jobs" : "/register"}
                  className="inline-flex items-center gap-2 min-h-11 px-6 py-2.5 rounded-[3px] border border-line-strong bg-surface hover:bg-surface-hover text-ink font-mono text-xs font-semibold uppercase tracking-wider transition-colors"
                >
                  <span>{isAuthenticated ? "View Job Postings" : "Create Account"}</span>
                  <FiFileText className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
                </Link>
              </div>
            </div>

            {/* Dot-Matrix Halftone Mountain Landscape (Anchored Bottom-Right) */}
            <div className="mt-4 sm:-mt-8 flex justify-end">
              <div className="w-full max-w-[680px]">
                <HalftoneMountainBackdrop />
              </div>
            </div>
          </section>

          {/* BAND 2: Verified Architecture & Capability Strip */}
          <section
            aria-label="Verified system architecture"
            className="relative border-b border-line px-6 sm:px-12 lg:px-14 py-7 bg-surface-hover/40"
          >
            <Crosshair position="bottom-left" />
            <Crosshair position="bottom-right" />

            <p className="section-kicker mb-5">
              VERIFIED ARCHITECTURE &amp; SCORING PIPELINE
            </p>

            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-6">
              {STACK_CAPABILITIES.map((item) => (
                <div key={item.label} className="space-y-1">
                  <p className="font-mono text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                    {item.label}
                  </p>
                  <p className="font-display text-sm font-bold text-ink">
                    {item.value}
                  </p>
                </div>
              ))}
            </div>
          </section>

          {/* BAND 3: Guardbase-Style 2-Column Split ("THE METHODOLOGY") */}
          <section
            id="methodology"
            className="relative border-b border-line px-6 sm:px-12 lg:px-14 py-12 sm:py-16"
          >
            <Crosshair position="bottom-left" />
            <Crosshair position="bottom-right" />

            <p className="section-kicker mb-8">
              THE METHODOLOGY
            </p>

            <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-12 items-start">
              {/* Left Editorial Narrative & Live Product Telemetry Card */}
              <div className="lg:col-span-5 space-y-6">
                <div className="space-y-3">
                  <h2 className="font-display text-2xl sm:text-3xl font-bold tracking-tight text-ink leading-snug">
                    What Keeps Hiring Teams In Control
                  </h2>
                  <p className="text-sm text-ink-secondary leading-relaxed">
                    Black-box AI scores obscure why a candidate ranked first. Smart Resume Screener separates every evaluation into four weighted, verifiable signals—empowering human recruiters to inspect evidence before shortlisting.
                  </p>
                </div>

                {/* Live Score Breakdown Product Preview */}
                <div
                  id="scoring-preview"
                  className="rounded-[6px] border border-line bg-surface p-5 shadow-xs space-y-4"
                >
                  <div className="flex items-start justify-between gap-3 pb-3 border-b border-line">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="inline-flex items-center rounded-[3px] bg-brand text-white px-2 py-0.5 font-mono text-xs font-semibold tabular-nums">
                          #1
                        </span>
                        <p className="text-sm font-bold text-ink truncate">
                          Elena Rostova
                        </p>
                      </div>
                      <p className="text-xs text-ink-muted mt-1 truncate">
                        Senior Backend Engineer · 6.5 yrs exp · Master&apos;s
                      </p>
                    </div>
                    <div className="text-right shrink-0">
                      <p className="font-display text-xl font-bold text-ink tabular-nums leading-none">
                        92.2
                        <span className="text-xs font-normal text-ink-muted"> / 100</span>
                      </p>
                      <span className="inline-block mt-1 font-mono text-[11px] text-brand font-semibold">
                        hybrid_v2
                      </span>
                    </div>
                  </div>

                  <div className="space-y-2.5">
                    {[
                      { label: "Required skills", weight: "40%", score: 92 },
                      { label: "Semantic similarity", weight: "30%", score: 86 },
                      { label: "Experience baseline", weight: "20%", score: 100 },
                      { label: "Education baseline", weight: "10%", score: 100 },
                    ].map((bar) => (
                      <div key={bar.label} className="space-y-1">
                        <div className="flex items-center justify-between text-xs">
                          <span className="font-medium text-ink-secondary">
                            {bar.label}{" "}
                            <span className="text-ink-muted tabular-nums">({bar.weight})</span>
                          </span>
                          <span className="font-semibold text-ink tabular-nums">
                            {bar.score} / 100
                          </span>
                        </div>
                        <div className="h-1.5 w-full rounded-full bg-surface-subtle overflow-hidden">
                          <div
                            className="h-full rounded-full bg-brand"
                            style={{ width: `${bar.score}%` }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>

                  <div className="pt-2 flex items-center gap-2 text-xs text-ink-muted">
                    <FiCheckCircle className="h-3.5 w-3.5 text-brand shrink-0" aria-hidden="true" />
                    <span>Structured decision support — recruiters make every hiring decision.</span>
                  </div>
                </div>
              </div>

              {/* Right Column: Numbered 01 / 02 / 03 / 04 Editorial Rows with Dotted Dividers */}
              <div className="lg:col-span-7 divide-y divide-dotted divide-line-strong">
                {METHODOLOGY_ITEMS.map((item, index) => {
                  const Icon = item.icon;
                  return (
                    <div
                      key={item.num}
                      className={`grid grid-cols-[36px_1fr_auto] gap-4 sm:gap-6 items-start ${
                        index === 0 ? "pb-7" : "py-7"
                      }`}
                    >
                      <span className="font-mono text-sm font-semibold text-ink-muted tabular-nums pt-0.5">
                        {item.num}
                      </span>

                      <div className="min-w-0 space-y-1.5">
                        <h3 className="font-display text-base sm:text-lg font-bold text-ink">
                          {item.title}
                        </h3>
                        <p className="text-xs sm:text-sm text-ink-muted leading-relaxed max-w-lg">
                          {item.description}
                        </p>
                      </div>

                      <span className="tech-icon-box" aria-hidden="true">
                        <Icon className="h-4 w-4" />
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          </section>

          {/* BAND 4: 3-Stage End-to-End Recruiting Workflow */}
          <section
            id="workflow"
            className="px-6 sm:px-12 lg:px-14 py-12 sm:py-14 bg-surface"
          >
            <p className="section-kicker mb-6">
              END-TO-END RECRUITING WORKFLOW
            </p>

            <div className="grid grid-cols-1 md:grid-cols-3 border border-line divide-y md:divide-y-0 md:divide-x divide-line">
              {[
                {
                  step: "01",
                  title: "Define Position Criteria",
                  text: "Create organization-scoped job postings with required skill tags, minimum experience, and baseline education.",
                  icon: FiLayers,
                },
                {
                  step: "02",
                  title: "Ingest & Review Resumes",
                  text: "Upload up to 100 PDF or DOCX files per batch. Inspect extracted plain text and review or edit parsed skills.",
                  icon: FiFileText,
                },
                {
                  step: "03",
                  title: "Rank & Export Shortlist",
                  text: "Run hybrid_v2 scoring, filter by minimum score or matched skill, and export selected candidates to CSV.",
                  icon: FiShield,
                },
              ].map((stage) => {
                const Icon = stage.icon;
                return (
                  <div key={stage.step} className="p-6 space-y-4 bg-surface">
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-xs font-semibold text-brand">
                        STEP {stage.step}
                      </span>
                      <span className="tech-icon-box" aria-hidden="true">
                        <Icon className="h-4 w-4" />
                      </span>
                    </div>
                    <div className="space-y-1.5">
                      <h3 className="font-display text-base font-bold text-ink">
                        {stage.title}
                      </h3>
                      <p className="text-xs text-ink-muted leading-relaxed">
                        {stage.text}
                      </p>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        </main>

        {/* Right Blueprint Hatch Gutter */}
        <div className="hidden lg:block arch-hatch-gutter border-l border-line" aria-hidden="true" />
      </div>

      {/* Architectural Footer */}
      <footer className="border-t border-line bg-surface px-6 sm:px-12 py-5 text-xs text-ink-muted">
        <div className="max-w-[1160px] mx-auto flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="inline-block h-2 w-2 bg-brand" aria-hidden="true" />
            <span className="font-semibold text-ink">Smart Resume Screener</span>
            <span>· Multi-organization AI recruiting workspace</span>
          </div>
          <span className="font-mono text-[11px]">
            hybrid_v2 · 0.40 skills + 0.30 semantic + 0.20 exp + 0.10 edu
          </span>
        </div>
      </footer>
    </div>
  );
}
