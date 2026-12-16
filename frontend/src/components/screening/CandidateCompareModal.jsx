import { useEffect, useId, useRef } from "react";
import { createPortal } from "react-dom";
import { LuCheck, LuCircleAlert, LuX } from "react-icons/lu";
import {
  CANONICAL_WEIGHT_COMPONENTS,
  HYBRID_V2_DEFAULT_WEIGHTS,
  formatScoreValue,
  formatWeightPercent,
  getScoreTier,
} from "../../utils/screeningDomain.js";
import Badge from "../ui/Badge.jsx";

const SCORE_TIER_META = {
  high: { label: "Strong match", variant: "success" },
  medium: { label: "Moderate match", variant: "neutral" },
  low: { label: "Low match", variant: "warning" },
};

function formatEducationValue(level, inProgress) {
  if (level) return level;
  if (inProgress) return `${inProgress} (in progress)`;
  return "Not specified";
}

export default function CandidateCompareModal({
  open = false,
  candidates = [],
  activeWeights = HYBRID_V2_DEFAULT_WEIGHTS,
  decisionsByResumeId = null,
  onClose,
  onInspectCandidate,
}) {
  const titleId = useId();
  const closeButtonRef = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const previouslyFocused = document.activeElement;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeButtonRef.current?.focus();

    function handleKeyDown(event) {
      if (event.key === "Escape") {
        event.stopPropagation();
        onClose?.();
      }
    }

    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      document.body.style.overflow = previousOverflow;
      if (previouslyFocused && typeof previouslyFocused.focus === "function") {
        previouslyFocused.focus();
      }
    };
  }, [open, onClose]);

  if (!open || candidates.length < 2) return null;

  const weights = activeWeights ?? HYBRID_V2_DEFAULT_WEIGHTS;
  const colsClass =
    candidates.length === 2
      ? "grid-cols-1 md:grid-cols-2"
      : "grid-cols-1 md:grid-cols-3";

  const modalContent = (
    <div
      className="fixed inset-0 z-[var(--z-modal,50)] flex items-center justify-center p-4 bg-[var(--scrim-subtle,rgba(15,23,42,0.35))] backdrop-blur-[2px] modal-backdrop"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose?.();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="w-full max-w-5xl max-h-[88vh] flex flex-col rounded-[20px] border border-line bg-surface shadow-[var(--shadow-modal)] overflow-hidden modal-panel"
      >
        <div className="shrink-0 flex items-start justify-between gap-4 border-b border-line px-5 sm:px-6 py-4 sm:py-5">
          <div className="min-w-0">
            <h2 id={titleId} className="text-base font-semibold text-ink">
              Compare candidates ({candidates.length})
            </h2>
            <p className="mt-0.5 text-xs text-ink-muted">
              Advisory hybrid_v2 comparison for recruiter triage only · Does not establish candidate ability or hiring fairness.
            </p>
          </div>
          <button
            ref={closeButtonRef}
            type="button"
            onClick={onClose}
            aria-label="Close comparison modal"
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-line bg-surface-subtle text-ink-secondary transition-colors hover:bg-surface-hover hover:text-ink active:scale-[0.97]"
          >
            <LuX className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-5 sm:p-6">
          <div className={`grid gap-5 ${colsClass}`}>
            {candidates.map((candidate) => {
              const displayName = candidate.candidate_name || candidate.filename;
              const tierKey = getScoreTier(candidate.overall_score);
              const tierMeta = SCORE_TIER_META[tierKey] ?? SCORE_TIER_META.low;
              const decision = decisionsByResumeId?.get(candidate.resume_id) ?? null;
              const matched = Array.isArray(candidate.matched_skills) ? candidate.matched_skills : [];
              const missing = Array.isArray(candidate.missing_skills) ? candidate.missing_skills : [];

              return (
                <article
                  key={candidate.resume_id}
                  className="rounded-2xl border border-line bg-surface-subtle/35 p-4 sm:p-5 flex flex-col gap-4 min-w-0"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="inline-flex h-6 min-w-6 shrink-0 items-center justify-center rounded-full bg-brand px-1.5 font-mono text-[11px] font-bold text-white tabular-nums">
                          #{candidate.rank}
                        </span>
                        <h3 className="text-sm font-semibold text-ink truncate" title={displayName}>
                          {displayName}
                        </h3>
                      </div>
                      <p className="mt-1 text-[11px] text-ink-muted truncate" title={candidate.filename}>
                        {candidate.filename}
                      </p>
                    </div>
                    <div className="text-right shrink-0 space-y-1">
                      <div className="font-mono text-lg font-semibold text-ink tabular-nums leading-none">
                        {formatScoreValue(candidate.overall_score)}%
                      </div>
                      <Badge variant={tierMeta.variant}>{tierMeta.label}</Badge>
                    </div>
                  </div>

                  <div className="space-y-2.5 rounded-xl border border-line bg-surface p-3.5">
                    {CANONICAL_WEIGHT_COMPONENTS.map((comp) => {
                      const raw = Number(candidate[`${comp.key}_score`]) || 0;
                      const clamped = Math.min(100, Math.max(0, raw));
                      const weightVal = weights[comp.key] ?? comp.defaultWeight;
                      return (
                        <div key={comp.key} className="space-y-1">
                          <div className="flex items-center justify-between gap-2 text-[11.5px]">
                            <span className="text-ink-secondary truncate">
                              {comp.label}{" "}
                              <span className="text-ink-muted">({formatWeightPercent(weightVal)})</span>
                            </span>
                            <span className="font-mono font-semibold text-ink tabular-nums shrink-0">
                              {formatScoreValue(raw)}%
                            </span>
                          </div>
                          <div
                            role="progressbar"
                            aria-label={`${comp.label} score for ${displayName}`}
                            aria-valuemin={0}
                            aria-valuemax={100}
                            aria-valuenow={Math.round(clamped)}
                            className="h-1.5 w-full rounded-full bg-surface-subtle overflow-hidden"
                          >
                            <div
                              className={`h-full rounded-full ${comp.barColorClass}`}
                              style={{ width: `${clamped}%` }}
                            />
                          </div>
                        </div>
                      );
                    })}
                  </div>

                  <dl className="grid grid-cols-2 gap-2.5 text-xs">
                    <div className="rounded-lg border border-line bg-surface px-3 py-2.5 min-w-0">
                      <dt className="text-[11px] text-ink-muted">Experience</dt>
                      <dd className="mt-0.5 font-medium text-ink tabular-nums truncate">
                        {candidate.experience_years != null
                          ? `${candidate.experience_years} yrs rel.`
                          : candidate.total_experience_years != null
                            ? `${candidate.total_experience_years} yrs total`
                            : "Not stated"}
                      </dd>
                    </div>
                    <div className="rounded-lg border border-line bg-surface px-3 py-2.5 min-w-0">
                      <dt className="text-[11px] text-ink-muted">Education</dt>
                      <dd className="mt-0.5 font-medium text-ink capitalize truncate">
                        {formatEducationValue(candidate.education_level, candidate.education_in_progress)}
                      </dd>
                    </div>
                  </dl>

                  <div className="space-y-3 text-xs">
                    <div>
                      <div className="flex items-center gap-1 text-[11px] font-medium text-success-text mb-1.5">
                        <LuCheck className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                        Matched skills ({matched.length})
                      </div>
                      {matched.length > 0 ? (
                        <div className="flex flex-wrap gap-1.5">
                          {matched.slice(0, 8).map((skill) => (
                            <span
                              key={skill}
                              className="max-w-full break-words rounded-full border border-success-border bg-success-bg px-2.5 py-0.5 text-[11px] text-success-text"
                            >
                              {skill}
                            </span>
                          ))}
                          {matched.length > 8 && (
                            <span className="text-[11px] text-ink-muted self-center">+{matched.length - 8}</span>
                          )}
                        </div>
                      ) : (
                        <p className="text-[11px] text-ink-muted">None</p>
                      )}
                    </div>

                    <div>
                      <div className="flex items-center gap-1 text-[11px] font-medium text-warning-text mb-1.5">
                        <LuCircleAlert className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                        Missing skills ({missing.length})
                      </div>
                      {missing.length > 0 ? (
                        <div className="flex flex-wrap gap-1.5">
                          {missing.slice(0, 8).map((skill) => (
                            <span
                              key={skill}
                              className="max-w-full break-words rounded-full border border-warning-border bg-warning-bg px-2.5 py-0.5 text-[11px] text-warning-text"
                            >
                              {skill}
                            </span>
                          ))}
                          {missing.length > 8 && (
                            <span className="text-[11px] text-ink-muted self-center">+{missing.length - 8}</span>
                          )}
                        </div>
                      ) : (
                        <p className="text-[11px] text-ink-muted">None missing</p>
                      )}
                    </div>
                  </div>

                  <div className="mt-auto pt-3 border-t border-line flex items-center justify-between gap-2 text-xs">
                    <span className="text-ink-muted capitalize">
                      Stage: <strong className="text-ink">{decision?.stage || "unreviewed"}</strong>
                    </span>
                    {onInspectCandidate && (
                      <button
                        type="button"
                        onClick={() => {
                          onClose?.();
                          onInspectCandidate(candidate.resume_id, {
                            screeningResult: candidate,
                            activeWeights: weights,
                          });
                        }}
                        className="font-medium text-ink underline-offset-2 hover:underline cursor-pointer"
                      >
                        Inspect resume
                      </button>
                    )}
                  </div>
                </article>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );

  if (typeof document === "undefined") {
    return modalContent;
  }

  return createPortal(modalContent, document.body);
}
