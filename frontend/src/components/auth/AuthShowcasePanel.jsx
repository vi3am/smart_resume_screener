import { useState } from "react";

const SHOWCASE_SLIDES = [
  {
    id: "scoring",
    label: "Transparent scoring showcase",
    captionTop: "Screen resumes faster",
    captionBottom: "with transparent scoring",
    title: "Backend Engineer",
    subtitle: "Sample · hybrid_v2",
    pill: "Skills 40%",
  },
  {
    id: "shortlist",
    label: "Candidate shortlisting showcase",
    captionTop: "Rank and shortlist talent",
    captionBottom: "in one clean view",
    title: "Shortlist Ready",
    subtitle: "3 of 24 candidates",
    pill: "CSV Export",
  },
  {
    id: "roles",
    label: "Role workspaces showcase",
    captionTop: "Collaborate securely across",
    captionBottom: "every hiring role",
    title: "Role Workspaces",
    subtitle: "Org-scoped access",
    pill: "RBAC",
  },
];

const SHORTLIST_SAMPLE_BARS = [
  { label: "S1", pct: 88 },
  { label: "S2", pct: 81 },
  { label: "S3", pct: 76 },
];

const ROLE_SAMPLE_PILLS = [
  {
    label: "Owner",
    classes: "bg-role-owner-soft text-role-owner-soft-text border-role-owner-border/20",
  },
  {
    label: "Recruiter",
    classes: "bg-role-recruiter-bg text-role-recruiter-text border-role-recruiter-border",
  },
  {
    label: "Viewer",
    classes: "bg-role-viewer-bg text-role-viewer-text border-role-viewer-border",
  },
];

function ScoreRingPreview({ percentage = 84 }) {
  const radius = 17;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference * (1 - percentage / 100);

  return (
    <div className="relative flex h-[44px] w-[44px] shrink-0 items-center justify-center">
      <svg className="h-[44px] w-[44px] -rotate-90" viewBox="0 0 44 44" aria-hidden="true">
        <circle
          cx="22"
          cy="22"
          r={radius}
          fill="none"
          stroke="#e6e6e1"
          strokeWidth="3.5"
        />
        <circle
          cx="22"
          cy="22"
          r={radius}
          fill="none"
          stroke="#059669"
          strokeWidth="3.5"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={dashOffset}
        />
      </svg>
      <span className="absolute text-[10px] font-semibold tabular-nums text-[#111111]">
        {percentage}%
      </span>
    </div>
  );
}

function CleanProductPreview({ slide }) {
  return (
    <div className="w-full max-w-[304px] space-y-3">
      {/* Main white preview card */}
      <div className="rounded-2xl border border-[#e6e6e1] bg-white p-5 shadow-[0_14px_32px_-16px_rgba(17,17,17,0.12)] text-left">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold text-[#111111]">
              {slide.title}
            </p>
            <p className="mt-0.5 text-[11px] font-mono text-[#787873]">
              {slide.subtitle}
            </p>
          </div>
          {slide.id === "scoring" && <ScoreRingPreview percentage={84} />}
        </div>

        {slide.id === "scoring" && (
          <div className="mt-4 space-y-2.5">
            <div className="h-1.5 w-full rounded-full bg-[#f0f0ec] overflow-hidden flex gap-0.5">
              <div className="h-full bg-[#059669]" style={{ width: "40%" }} />
              <div className="h-full bg-[#111111]" style={{ width: "30%" }} />
              <div className="h-full bg-[#8a8a85]" style={{ width: "20%" }} />
              <div className="h-full bg-[#d4d4ce]" style={{ width: "10%" }} />
            </div>
            <div className="flex items-center gap-1.5">
              <span className="inline-flex items-center rounded-full border border-[#a7f3d0] bg-[#ecfdf5] px-2.5 py-0.5 text-[10px] font-medium text-[#065f46]">
                {slide.pill}
              </span>
              <span className="inline-flex items-center rounded-full border border-[#e6e6e1] bg-[#f7f7f5] px-2.5 py-0.5 text-[10px] font-medium text-[#52524e]">
                Semantic 30%
              </span>
            </div>
          </div>
        )}

        {slide.id === "shortlist" && (
          <div className="mt-4 space-y-2.5">
            <div className="space-y-2">
              {SHORTLIST_SAMPLE_BARS.map((item, idx) => (
                <div key={item.label} className="flex items-center gap-2.5">
                  <span className="w-5 text-[10px] font-mono text-[#787873]">{item.label}</span>
                  <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-[#f0f0ec]">
                    <div
                      className={`h-full rounded-full ${idx === 0 ? "bg-[#059669]" : "bg-[#111111]"}`}
                      style={{ width: `${item.pct}%` }}
                    />
                  </div>
                  <span className="w-7 text-right text-[10px] font-medium tabular-nums text-[#111111]">
                    {item.pct}%
                  </span>
                </div>
              ))}
            </div>
            <div className="pt-0.5">
              <span className="inline-flex items-center rounded-full border border-[#a7f3d0] bg-[#ecfdf5] px-2.5 py-0.5 text-[10px] font-medium text-[#065f46]">
                {slide.pill}
              </span>
            </div>
          </div>
        )}

        {slide.id === "roles" && (
          <div className="mt-4 flex flex-wrap items-center gap-1.5">
            {ROLE_SAMPLE_PILLS.map((roleItem) => (
              <span
                key={roleItem.label}
                className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[10px] font-medium ${roleItem.classes}`}
              >
                {roleItem.label}
              </span>
            ))}
            <span className="inline-flex items-center rounded-full border border-[#e6e6e1] bg-[#f7f7f5] px-2.5 py-0.5 text-[10px] font-mono text-[#52524e]">
              {slide.pill}
            </span>
          </div>
        )}
      </div>

      {/* Subtle architectural stat strip */}
      <div className="grid grid-cols-2 gap-2.5">
        <div className="rounded-xl border border-[#e6e6e1] bg-white/80 px-3.5 py-2.5">
          <p className="text-[10px] font-medium text-[#787873]">Scoring</p>
          <p className="text-xs font-semibold text-[#111111] mt-0.5 font-mono">Deterministic</p>
        </div>
        <div className="rounded-xl border border-[#e6e6e1] bg-white/80 px-3.5 py-2.5">
          <p className="text-[10px] font-medium text-[#787873]">Tenancy</p>
          <p className="text-xs font-semibold text-[#059669] mt-0.5 font-mono">Isolated</p>
        </div>
      </div>
    </div>
  );
}

export default function AuthShowcasePanel({ variant = "login" }) {
  const [activeSlide, setActiveSlide] = useState(() => (variant === "register" ? 2 : 0));
  const currentSlide = SHOWCASE_SLIDES[activeSlide] ?? SHOWCASE_SLIDES[0];

  return (
    <div className="relative flex w-full flex-col justify-between overflow-hidden rounded-[22px] bg-[#f7f7f5] border border-[#e6e6e1] px-8 py-8 xl:px-10 xl:py-10 select-none">
      {/* Minimal Top Bar */}
      <div className="flex items-center justify-between gap-3">
        <span className="inline-flex items-center gap-2 rounded-full border border-[#e6e6e1] bg-white px-3 py-1 font-mono text-[11px] font-medium text-[#111111]">
          <span className="h-1.5 w-1.5 rounded-full bg-[#059669]" aria-hidden="true" />
          hybrid_v2
        </span>
        <span className="text-[11px] font-medium text-[#787873]">Sample preview</span>
      </div>

      {/* Central Visual Stage */}
      <div
        id={`showcase-panel-${currentSlide.id}`}
        role="tabpanel"
        aria-labelledby={`showcase-tab-${currentSlide.id}`}
        className="my-auto flex items-center justify-center py-6"
      >
        <CleanProductPreview slide={currentSlide} />
      </div>

      {/* Interactive Indicator Dots & Concise Tagline */}
      <div className="flex flex-col items-center text-center">
        <div
          role="tablist"
          aria-label="Workspace highlights"
          className="mb-3 flex items-center justify-center"
        >
          {SHOWCASE_SLIDES.map((slide, index) => {
            const isSelected = activeSlide === index;
            return (
              <button
                key={slide.id}
                id={`showcase-tab-${index}`}
                type="button"
                role="tab"
                aria-selected={isSelected}
                aria-controls={`showcase-panel-${slide.id}`}
                aria-label={slide.label}
                tabIndex={isSelected ? 0 : -1}
                onClick={() => setActiveSlide(index)}
                onKeyDown={(event) => {
                  const total = SHOWCASE_SLIDES.length;
                  let next = null;
                  if (event.key === "ArrowRight") next = (index + 1) % total;
                  else if (event.key === "ArrowLeft") next = (index - 1 + total) % total;
                  else if (event.key === "Home") next = 0;
                  else if (event.key === "End") next = total - 1;
                  if (next !== null) {
                    event.preventDefault();
                    setActiveSlide(next);
                    document.getElementById(`showcase-tab-${next}`)?.focus();
                  }
                }}
                className="min-h-6 min-w-6 inline-flex items-center justify-center px-1"
              >
                <span
                  aria-hidden="true"
                  className={`h-1.5 rounded-full transition-all duration-200 ${
                    isSelected
                      ? "w-6 bg-[#111111]"
                      : "w-1.5 bg-[#d4d4ce] hover:bg-[#8a8a85]"
                  }`}
                />
              </button>
            );
          })}
        </div>

        <p className="text-[17px] leading-[1.35] tracking-[-0.02em] text-[#52524e]">
          {currentSlide.captionTop}
          <span className="block font-semibold text-[#111111]">
            {currentSlide.captionBottom}
          </span>
        </p>
      </div>
    </div>
  );
}
