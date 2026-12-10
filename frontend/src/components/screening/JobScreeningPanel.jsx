import { useId, useState } from "react";
import {
  LuInfo,
  LuLoaderCircle,
  LuPlay,
  LuRefreshCw,
  LuSlidersHorizontal,
  LuTriangleAlert,
} from "react-icons/lu";
import {
  CANONICAL_WEIGHT_COMPONENTS,
  HYBRID_V2_DEFAULT_WEIGHTS,
  SCORING_WEIGHT_PRESETS,
  SUPPORTED_SCORING_METHOD,
  formatWeightPercent,
  normalizeDraftWeights,
} from "../../utils/screeningDomain.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Badge from "../ui/Badge.jsx";
import Button from "../ui/Button.jsx";

function resolveWeightPercent(value, fallbackRatio) {
  if (value !== null && value !== undefined && value !== "") {
    const parsed = Number(value);
    if (Number.isFinite(parsed)) {
      return Math.round(parsed * 100);
    }
  }
  return Math.round(fallbackRatio * 100);
}

export default function JobScreeningPanel({
  jobTitle,
  resumesLoaded = false,
  totalResumesCount = 0,
  eligibleResumesCount = 0,
  canRunScreening = false,
  isSuspended = false,
  hasExistingRun = false,
  isViewingHistorical = false,
  staleness = { isStale: false, reason: "" },
  running = false,
  syncing = false,
  runError = "",
  runSuccessNotice = "",
  activeMethod = SUPPORTED_SCORING_METHOD,
  activeWeights = HYBRID_V2_DEFAULT_WEIGHTS,
  draftWeights = HYBRID_V2_DEFAULT_WEIGHTS,
  onChangeDraftWeights,
  onRunScreening,
  onDismissError,
  onDismissSuccess,
}) {
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [weightsOpen, setWeightsOpen] = useState(false);
  const detailsPanelId = useId();
  const weightsPanelId = useId();

  const weights = activeWeights ?? HYBRID_V2_DEFAULT_WEIGHTS;
  const skillsPct = resolveWeightPercent(weights.skills, HYBRID_V2_DEFAULT_WEIGHTS.skills);
  const experiencePct = resolveWeightPercent(weights.experience, HYBRID_V2_DEFAULT_WEIGHTS.experience);
  const educationPct = resolveWeightPercent(weights.education, HYBRID_V2_DEFAULT_WEIGHTS.education);
  const semanticPct = resolveWeightPercent(weights.semantic, HYBRID_V2_DEFAULT_WEIGHTS.semantic);
  const isCustomWeights =
    skillsPct !== Math.round(HYBRID_V2_DEFAULT_WEIGHTS.skills * 100)
    || experiencePct !== Math.round(HYBRID_V2_DEFAULT_WEIGHTS.experience * 100)
    || educationPct !== Math.round(HYBRID_V2_DEFAULT_WEIGHTS.education * 100)
    || semanticPct !== Math.round(HYBRID_V2_DEFAULT_WEIGHTS.semantic * 100);
  const weightSliderMeta = CANONICAL_WEIGHT_COMPONENTS.map((comp) => ({
    key: comp.key,
    label: comp.label,
    dot: comp.barColorClass,
  }));
  const currentDraft = draftWeights ?? HYBRID_V2_DEFAULT_WEIGHTS;
  const totalWeightPercent = weightSliderMeta.reduce(
    (sum, item) => sum + Math.round((Number(currentDraft[item.key]) || 0) * 100),
    0,
  );
  const weightsValid = totalWeightPercent === 100;
  const excludedCount = Math.max(0, totalResumesCount - eligibleResumesCount);
  const noEligibleResumes = resumesLoaded && eligibleResumesCount === 0;
  const buttonDisabled =
    running || !canRunScreening || !resumesLoaded || noEligibleResumes || !weightsValid;
  const methodLabel = activeMethod || SUPPORTED_SCORING_METHOD;

  function handleSliderChange(key, nextPercent) {
    if (!onChangeDraftWeights) return;
    const clamped = Math.min(100, Math.max(0, Number(nextPercent) || 0));
    onChangeDraftWeights({
      ...currentDraft,
      [key]: Number((clamped / 100).toFixed(2)),
    });
  }

  function handleNormalizeWeights() {
    if (!onChangeDraftWeights || totalWeightPercent <= 0) return;
    onChangeDraftWeights(normalizeDraftWeights(currentDraft));
  }

  return (
    <div className="surface-card rounded-[16px] p-4 sm:p-5 space-y-3.5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="min-w-0 flex-1 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold text-ink">AI screening</h3>
            <span className="rounded-full bg-surface-subtle border border-line px-2 py-0.5 font-mono text-[11px] font-medium text-ink-secondary">
              {methodLabel}
            </span>
            {isCustomWeights && (
              <Badge variant="info">
                Custom weights
              </Badge>
            )}
            {isViewingHistorical && !running && (
              <Badge variant="info">
                Historical run
              </Badge>
            )}
            {staleness.isStale && !running && (
              <Badge variant="warning" icon={LuTriangleAlert}>
                Outdated
              </Badge>
            )}
            {hasExistingRun && !isViewingHistorical && !staleness.isStale && !running && (
              <Badge variant="success" dot>
                Up to date
              </Badge>
            )}
            {syncing && !running && (
              <Badge variant="info" icon={LuLoaderCircle} iconClassName="animate-spin">
                Updating
              </Badge>
            )}
            <button
              type="button"
              aria-expanded={detailsOpen}
              aria-controls={detailsPanelId}
              aria-label="Toggle scoring breakdown and eligibility details"
              title="Scoring weights and eligibility details"
              onClick={() => setDetailsOpen((prev) => !prev)}
              className={`inline-flex h-7 w-7 items-center justify-center rounded-full border transition-colors ${
                detailsOpen
                  ? "border-ink bg-ink text-white"
                  : "border-line bg-surface-subtle text-ink-muted hover:text-ink hover:border-line-strong"
              }`}
            >
              <LuInfo className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
            {canRunScreening && onChangeDraftWeights && (
              <button
                type="button"
                aria-expanded={weightsOpen}
                aria-controls={weightsPanelId}
                onClick={() => setWeightsOpen((prev) => !prev)}
                className={`inline-flex h-7 items-center gap-1.5 rounded-full border px-2.5 text-[11px] font-medium transition-colors ${
                  weightsOpen
                    ? "border-ink bg-ink text-white"
                    : "border-line bg-surface-subtle text-ink-secondary hover:text-ink hover:border-line-strong"
                }`}
              >
                <LuSlidersHorizontal className="h-3 w-3" aria-hidden="true" />
                Weights
              </button>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-3 text-xs text-ink-muted">
            <div
              className="h-1.5 w-32 sm:w-40 rounded-full bg-surface-subtle overflow-hidden flex gap-0.5 shrink-0"
              aria-hidden="true"
            >
              <div
                className="h-full bg-brand"
                style={{ width: `${skillsPct}%` }}
              />
              <div
                className="h-full bg-brand-periwinkle"
                style={{ width: `${experiencePct}%` }}
              />
              <div
                className="h-full bg-[#c8c8c2]"
                style={{ width: `${educationPct}%` }}
              />
              <div
                className="h-full bg-brand-accent"
                style={{ width: `${semanticPct}%` }}
              />
            </div>

            {resumesLoaded && (
              <span className="tabular-nums">
                <strong className="font-semibold text-ink">{eligibleResumesCount}</strong> ready
                {excludedCount > 0 && (
                  <span title="Queued, processing, or failed resumes are excluded until extraction completes">
                    {" "}· {excludedCount} pending
                  </span>
                )}
              </span>
            )}
          </div>

          <p className="text-[11px] text-ink-muted">
            Advisory score · Human review required.
          </p>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {canRunScreening ? (
            <Button
              type="button"
              variant="primary"
              size="sm"
              className="rounded-full! bg-[#111111]! hover:bg-black! text-white! px-4 shadow-none!"
              disabled={buttonDisabled}
              loading={running}
              loadingLabel="Scoring..."
              onClick={onRunScreening}
            >
              {hasExistingRun || staleness.isStale ? (
                <LuRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              ) : (
                <LuPlay className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              {hasExistingRun || staleness.isStale ? "Re-run screening" : "Run screening"}
            </Button>
          ) : isSuspended ? (
            <Badge variant="neutral">Suspended</Badge>
          ) : (
            <span className="inline-flex items-center rounded-full border border-[#e6e6e1] bg-[#fafaf8] px-2.5 py-1 text-[11px] font-medium text-[#6b6b6b]">
              Review only
            </span>
          )}
        </div>
      </div>

      {weightsOpen && canRunScreening && onChangeDraftWeights && (
        <div
          id={weightsPanelId}
          className="rounded-xl border border-line bg-surface-subtle/45 p-4 space-y-3"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Scoring weight presets">
              {SCORING_WEIGHT_PRESETS.map((preset) => {
                const isSelected = weightSliderMeta.every(
                  ({ key }) => Math.round((Number(currentDraft[key]) || 0) * 100) === Math.round(preset.weights[key] * 100),
                );
                return (
                  <button
                    key={preset.id}
                    type="button"
                    disabled={running}
                    onClick={() => onChangeDraftWeights({ ...preset.weights })}
                    className={`rounded-full border px-2.5 py-1 text-xs font-medium transition-colors ${
                      isSelected
                        ? "border-ink bg-ink text-white"
                        : "border-line bg-surface text-ink-secondary hover:bg-surface-hover"
                    }`}
                  >
                    {preset.label}
                  </button>
                );
              })}
            </div>

            <div className="flex items-center gap-2 text-xs">
              <span
                className={`font-semibold tabular-nums ${
                  weightsValid ? "text-success-text" : "text-danger-text"
                }`}
              >
                Total: {totalWeightPercent}%
              </span>
              {!weightsValid && totalWeightPercent > 0 && (
                <button
                  type="button"
                  disabled={running}
                  onClick={handleNormalizeWeights}
                  className="text-xs font-semibold text-brand hover:underline"
                >
                  Normalize to 100%
                </button>
              )}
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            {weightSliderMeta.map((item) => {
              const pct = Math.round((Number(currentDraft[item.key]) || 0) * 100);
              return (
                <label
                  key={item.key}
                  className="rounded-lg border border-line bg-surface px-3 py-2.5 space-y-1.5 block"
                >
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="inline-flex items-center gap-1.5 font-medium text-ink-secondary">
                      <span className={`h-2 w-2 rounded-full shrink-0 ${item.dot}`} aria-hidden="true" />
                      {item.label}
                    </span>
                    <span className="font-semibold text-ink tabular-nums">{pct}%</span>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={100}
                    step={5}
                    value={pct}
                    disabled={running}
                    onChange={(event) => handleSliderChange(item.key, event.target.value)}
                    className="w-full accent-[#111111]"
                  />
                </label>
              );
            })}
          </div>

          {!weightsValid && (
            <p className="text-xs text-danger-text">
              Weights must total 100% before running screening.
            </p>
          )}
        </div>
      )}

      {detailsOpen && (
        <div
          id={detailsPanelId}
          className="rounded-xl border border-line bg-surface-subtle/45 p-4 space-y-3"
        >
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            {CANONICAL_WEIGHT_COMPONENTS.map((comp) => (
              <div
                key={comp.key}
                className="rounded-lg border border-line bg-surface px-3 py-2 flex items-center justify-between gap-2 text-xs"
              >
                <span className="inline-flex items-center gap-1.5 text-ink-secondary font-medium min-w-0">
                  <span className={`h-2 w-2 rounded-full shrink-0 ${comp.barColorClass}`} aria-hidden="true" />
                  <span className="truncate">{comp.label}</span>
                </span>
                <span className="font-semibold text-ink tabular-nums">
                  {formatWeightPercent(weights[comp.key] ?? comp.defaultWeight)}
                </span>
              </div>
            ))}
          </div>

          <p className="text-xs text-ink-secondary leading-relaxed">
            Scores <span className="font-medium text-ink">{jobTitle}</span> against resumes with
            status <span className="font-medium text-ink">Completed</span>. Starting a new run
            requires recruiter, admin, or owner permissions.
          </p>
        </div>
      )}

      {running && (
        <GlobalNoticeBanner
          variant="info"
          title="Scoring resumes"
          message={`Computing ${methodLabel} match scores…`}
        />
      )}

      {staleness.isStale && !running && (
        <GlobalNoticeBanner
          variant="warning"
          title="Results outdated"
          message={
            canRunScreening
              ? staleness.reason
              : `${staleness.reason} A recruiter, admin, or owner must re-run screening to refresh these scores.`
          }
        />
      )}

      {!hasExistingRun && !staleness.isStale && !noEligibleResumes && !canRunScreening && !isSuspended && !running && (
        <div className="rounded-lg border border-line bg-surface-subtle/60 px-3.5 py-2.5 text-xs text-ink-secondary flex items-center gap-2">
          <LuInfo className="h-4 w-4 text-ink-muted shrink-0" aria-hidden="true" />
          <p>
            Waiting for a recruiter to run screening.
          </p>
        </div>
      )}

      {noEligibleResumes && !running && (
        <div className="rounded-lg border border-line bg-surface-subtle/60 px-3.5 py-2.5 text-xs text-ink-secondary flex items-center gap-2">
          <LuInfo className="h-4 w-4 text-ink-muted shrink-0" aria-hidden="true" />
          <p>
            {totalResumesCount === 0
              ? (canRunScreening
                ? "Upload a PDF or DOCX resume to start."
                : "No processed resumes yet.")
              : "Waiting for resumes to finish processing."}
          </p>
        </div>
      )}

      {runSuccessNotice && (
        <GlobalNoticeBanner
          variant="success"
          title="Screening complete"
          message={runSuccessNotice}
          onDismiss={onDismissSuccess}
        />
      )}

      {runError && (
        <GlobalNoticeBanner
          variant="error"
          title="Screening failed"
          message={runError}
          onDismiss={onDismissError}
        />
      )}

      <span role="status" aria-live="polite" className="sr-only">
        {running
          ? "Running AI candidate screening."
          : runSuccessNotice || runError || ""}
      </span>
    </div>
  );
}
