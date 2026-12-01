import { useState } from "react";

const SHOWCASE_SLIDES = [
  {
    id: "scoring",
    label: "Transparent scoring showcase",
    captionTop: "Screen every resume faster",
    captionBottom: "with transparent hybrid scoring",
    title: "Backend Engineer",
    subtitle: "24 resumes · hybrid_v2",
    pill: "Skills 40%",
  },
  {
    id: "shortlist",
    label: "Candidate shortlisting showcase",
    captionTop: "Rank and shortlist talent",
    captionBottom: "in one clean view",
    title: "Shortlist Ready",
    subtitle: "Top 3 of 24 candidates",
    pill: "CSV Ready",
  },
  {
    id: "roles",
    label: "Role workspaces showcase",
    captionTop: "Collaborate securely across",
    captionBottom: "every hiring role",
    title: "Role Workspaces",
    subtitle: "Organization-scoped access",
    pill: "Org isolated",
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
    <div className="relative flex h-[46px] w-[46px] shrink-0 items-center justify-center">
      <svg className="h-[46px] w-[46px] -rotate-90" viewBox="0 0 44 44" aria-hidden="true">
        <circle
          cx="22"
          cy="22"
          r={radius}
          fill="none"
          stroke="#e2efe6"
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
      <span className="absolute text-[10px] font-bold tabular-nums text-[#111111]">
        {percentage}%
      </span>
    </div>
  );
}

function EditorialIllustration({ slideId }) {
  if (slideId === "shortlist") {
    return (
      <svg
        viewBox="0 0 320 200"
        className="w-full max-w-[300px] h-auto"
        fill="none"
        aria-hidden="true"
      >
        {/* Soft mint orbital halo */}
        <path
          d="M52 138 C32 82, 82 28, 162 30 C238 32, 286 78, 268 136"
          stroke="#a7f3d0"
          strokeWidth="2.5"
          strokeLinecap="round"
          strokeDasharray="6 6"
        />
        {/* Desk surface */}
        <rect x="34" y="156" width="252" height="10" rx="5" fill="#111111" />
        {/* Document folder card */}
        <rect x="86" y="64" width="148" height="92" rx="14" fill="#ffffff" stroke="#111111" strokeWidth="2.2" />
        <rect x="104" y="82" width="66" height="8" rx="4" fill="#111111" />
        <rect x="104" y="98" width="112" height="6" rx="3" fill="#d1fae5" />
        <rect x="104" y="112" width="92" height="6" rx="3" fill="#e5e7eb" />
        <rect x="104" y="126" width="76" height="6" rx="3" fill="#e5e7eb" />
        {/* Check badge */}
        <circle cx="218" cy="66" r="18" fill="#bbf7d0" stroke="#111111" strokeWidth="2" />
        <path
          d="M210 66 L216 72 L227 60"
          stroke="#111111"
          strokeWidth="2.4"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        {/* Minimalist potted leaf */}
        <path d="M52 156 L58 132 L74 132 L80 156 Z" fill="#6ee7b7" stroke="#111111" strokeWidth="2" />
        <path d="M66 132 C58 118, 50 112, 48 102 C60 104, 68 114, 66 132 Z" fill="#059669" />
        <path d="M66 132 C74 116, 84 112, 86 102 C74 104, 66 114, 66 132 Z" fill="#6ee7b7" stroke="#111111" strokeWidth="1.6" />
      </svg>
    );
  }

  if (slideId === "roles") {
    return (
      <svg
        viewBox="0 0 320 200"
        className="w-full max-w-[300px] h-auto"
        fill="none"
        aria-hidden="true"
      >
        {/* Connection arcs */}
        <path
          d="M66 96 C92 40, 228 40, 254 96"
          stroke="#a7f3d0"
          strokeWidth="2.5"
          strokeLinecap="round"
        />
        <circle cx="64" cy="98" r="24" fill="#d1fae5" stroke="#111111" strokeWidth="2" />
        <circle cx="64" cy="91" r="7" fill="#111111" />
        <path d="M50 112 C53 103, 75 103, 78 112" stroke="#111111" strokeWidth="2.2" strokeLinecap="round" />

        <circle cx="256" cy="98" r="24" fill="#ffffff" stroke="#111111" strokeWidth="2" />
        <circle cx="256" cy="91" r="7" fill="#059669" />
        <path d="M242 112 C245 103, 267 103, 270 112" stroke="#111111" strokeWidth="2.2" strokeLinecap="round" />

        {/* Center workspace hub */}
        <rect x="110" y="64" width="100" height="86" rx="18" fill="#ffffff" stroke="#111111" strokeWidth="2.2" />
        <circle cx="160" cy="94" r="14" fill="#bbf7d0" stroke="#111111" strokeWidth="2" />
        <path d="M154 94 L158 98 L167 89" stroke="#111111" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
        <rect x="130" y="120" width="60" height="7" rx="3.5" fill="#111111" />
        <rect x="140" y="133" width="40" height="5" rx="2.5" fill="#6ee7b7" />
      </svg>
    );
  }

  return (
    <svg
      viewBox="0 0 320 200"
      className="w-full max-w-[300px] h-auto"
      fill="none"
      aria-hidden="true"
    >
      {/* Orbital sketch curves */}
      <path
        d="M54 94 C44 50, 108 26, 160 44 C214 24, 276 52, 266 98"
        stroke="#a7f3d0"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
      {/* Left candidate avatar medallion */}
      <circle cx="62" cy="70" r="21" fill="#d1fae5" stroke="#111111" strokeWidth="1.8" />
      <circle cx="62" cy="64" r="6" fill="#111111" />
      <path d="M51 82 C54 74, 70 74, 73 82" stroke="#111111" strokeWidth="2" strokeLinecap="round" />

      {/* Right candidate avatar medallion */}
      <circle cx="258" cy="110" r="21" fill="#ffffff" stroke="#111111" strokeWidth="1.8" />
      <circle cx="258" cy="104" r="6" fill="#059669" />
      <path d="M247 122 C250 114, 266 114, 269 122" stroke="#111111" strokeWidth="2" strokeLinecap="round" />

      {/* Center reviewer torso & sweater */}
      <circle cx="160" cy="68" r="14" fill="#ffffff" stroke="#111111" strokeWidth="2.2" />
      <path
        d="M148 64 C150 53, 170 53, 172 64 C168 61, 152 61, 148 64 Z"
        fill="#111111"
      />
      <path
        d="M114 146 C114 106, 134 90, 160 90 C186 90, 206 106, 206 146 Z"
        fill="#6ee7b7"
        stroke="#111111"
        strokeWidth="2.2"
      />
      {/* Subtle geometric check mark on sweater */}
      <path
        d="M152 118 L158 124 L170 111"
        stroke="#ffffff"
        strokeWidth="2.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      {/* Base ground line */}
      <path d="M76 146 H244" stroke="#111111" strokeWidth="2.2" strokeLinecap="round" />
    </svg>
  );
}

function CleanProductPreview({ slide }) {
  return (
    <div className="w-full max-w-[330px] flex flex-col items-center">
      <EditorialIllustration slideId={slide.id} />

      {/* Floating white summary card */}
      <div className="-mt-6 w-full max-w-[292px] rounded-2xl border border-[#111111]/10 bg-white p-4 shadow-[0_20px_44px_-22px_rgba(17,17,17,0.18)] text-left">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="truncate text-[13.5px] font-semibold text-[#111111]">
              {slide.title}
            </p>
            <p className="mt-0.5 text-[11px] font-mono text-[#6b7280]">
              {slide.subtitle}
            </p>
          </div>
          {slide.id === "scoring" && <ScoreRingPreview percentage={84} />}
        </div>

        {slide.id === "scoring" && (
          <div className="mt-3 space-y-2">
            <div className="h-1.5 w-full rounded-full bg-[#f0f3f1] overflow-hidden flex gap-0.5">
              <div className="h-full bg-[#059669]" style={{ width: "40%" }} />
              <div className="h-full bg-[#111111]" style={{ width: "30%" }} />
              <div className="h-full bg-[#8a8a85]" style={{ width: "20%" }} />
              <div className="h-full bg-[#d4d4ce]" style={{ width: "10%" }} />
            </div>
            <div className="flex items-center gap-1.5">
              <span className="inline-flex items-center rounded-full border border-[#a7f3d0] bg-[#ecfdf5] px-2.5 py-0.5 text-[10px] font-medium text-[#065f46]">
                {slide.pill}
              </span>
              <span className="inline-flex items-center rounded-full border border-[#e5e7eb] bg-[#f8f9fa] px-2.5 py-0.5 text-[10px] font-medium text-[#52524e]">
                Semantic 30%
              </span>
            </div>
          </div>
        )}

        {slide.id === "shortlist" && (
          <div className="mt-3 space-y-2">
            <div className="space-y-1.5">
              {SHORTLIST_SAMPLE_BARS.map((item, idx) => (
                <div key={item.label} className="flex items-center gap-2.5">
                  <span className="w-5 text-[10px] font-mono text-[#6b7280]">{item.label}</span>
                  <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-[#f0f3f1]">
                    <div
                      className={`h-full rounded-full ${idx === 0 ? "bg-[#059669]" : "bg-[#111111]"}`}
                      style={{ width: `${item.pct}%` }}
                    />
                  </div>
                  <span className="w-7 text-right text-[10px] font-semibold tabular-nums text-[#111111]">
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
          <div className="mt-3 flex flex-wrap items-center gap-1.5">
            {ROLE_SAMPLE_PILLS.map((roleItem) => (
              <span
                key={roleItem.label}
                className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[10px] font-medium ${roleItem.classes}`}
              >
                {roleItem.label}
              </span>
            ))}
            <span className="inline-flex items-center rounded-full border border-[#e5e7eb] bg-[#f8f9fa] px-2.5 py-0.5 text-[10px] font-mono text-[#52524e]">
              {slide.pill}
            </span>
          </div>
        )}
      </div>
    </div>
  );
}

export default function AuthShowcasePanel({ variant = "login" }) {
  const [activeSlide, setActiveSlide] = useState(() => (variant === "register" ? 2 : 0));
  const currentSlide = SHOWCASE_SLIDES[activeSlide] ?? SHOWCASE_SLIDES[0];

  return (
    <div className="relative flex w-full flex-col justify-between overflow-hidden rounded-[30px] bg-[#f2f8f4] border border-[#e2efe6] px-8 py-8 xl:px-12 xl:py-10 select-none">
      {/* Subtle Top Pill Bar */}
      <div className="flex items-center justify-between gap-3">
        <span className="inline-flex items-center gap-2 rounded-full border border-[#dcebe2] bg-white/85 px-3 py-1 font-mono text-[11px] font-medium text-[#111111]">
          <span className="h-1.5 w-1.5 rounded-full bg-[#059669]" aria-hidden="true" />
          hybrid_v2
        </span>
        <span className="text-[11px] font-medium text-[#6b7280]">Sample preview</span>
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
          className="mb-4 flex items-center justify-center"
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
                      ? "w-7 bg-[#111111]"
                      : "w-1.5 bg-[#c5dcd0] hover:bg-[#8a8a85]"
                  }`}
                />
              </button>
            );
          })}
        </div>

        <p className="text-[20px] xl:text-[22px] leading-[1.3] tracking-[-0.025em] text-[#4a4f4c]">
          {currentSlide.captionTop}
          <span className="block font-semibold text-[#111111]">
            {currentSlide.captionBottom}
          </span>
        </p>
      </div>
    </div>
  );
}
