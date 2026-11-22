import {
  FiAlertTriangle,
  FiCheckCircle,
  FiCpu,
  FiInfo,
  FiPlay,
  FiRefreshCw,
} from "react-icons/fi";
import {
  HYBRID_V2_DEFAULT_WEIGHTS,
  SUPPORTED_SCORING_METHOD,
  formatWeightPercent,
} from "../../utils/screeningDomain.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Badge from "../ui/Badge.jsx";
import Button from "../ui/Button.jsx";

export default function JobScreeningPanel({
  jobTitle,
  resumesLoaded = false,
  totalResumesCount = 0,
  eligibleResumesCount = 0,
  canRunScreening = false,
  isSuspended = false,
  hasExistingRun = false,
  staleness = { isStale: false, reason: "" },
  running = false,
  runError = "",
  runSuccessNotice = "",
  activeMethod = SUPPORTED_SCORING_METHOD,
  activeWeights = HYBRID_V2_DEFAULT_WEIGHTS,
  onRunScreening,
  onDismissError,
  onDismissSuccess,
}) {
  const weights = activeWeights ?? HYBRID_V2_DEFAULT_WEIGHTS;
  const excludedCount = Math.max(0, totalResumesCount - eligibleResumesCount);
  const noEligibleResumes = resumesLoaded && eligibleResumesCount === 0;
  const buttonDisabled = running || !canRunScreening || !resumesLoaded || noEligibleResumes;

  return (
    <div className="surface-card p-5 sm:p-6 space-y-4">
      <div className="flex flex-col lg:flex-row lg:items-start justify-between gap-4">
        <div className="min-w-0 flex-1 space-y-2">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="tech-icon-box" aria-hidden="true">
              <FiCpu className="h-4 w-4" />
            </span>
            <h3 className="text-sm font-bold text-ink">
              AI candidate screening
            </h3>
            {staleness.isStale && (
              <Badge variant="warning" icon={FiAlertTriangle}>
                Re-run required
              </Badge>
            )}
          </div>

          <p className="text-xs text-ink-secondary leading-relaxed max-w-2xl">
            Score completed resumes against{" "}
            <span className="font-medium text-ink break-words">{jobTitle}</span>{" "}
            using the four-component <span className="font-mono">{activeMethod || SUPPORTED_SCORING_METHOD}</span>{" "}
            model. Scores provide structured screening assistance for human review and are not automated hiring decisions.
          </p>

          <div className="space-y-2.5 pt-1 max-w-2xl">
            <div
              className="h-2 w-full rounded-full bg-surface-subtle overflow-hidden flex gap-0.5"
              aria-hidden="true"
            >
              <div
                className="h-full bg-brand"
                style={{ width: `${Math.round((Number(weights.skills) || 0.4) * 100)}%` }}
              />
              <div
                className="h-full bg-brand-accent"
                style={{ width: `${Math.round((Number(weights.semantic) || 0.3) * 100)}%` }}
              />
              <div
                className="h-full bg-brand-periwinkle"
                style={{ width: `${Math.round((Number(weights.experience) || 0.2) * 100)}%` }}
              />
              <div
                className="h-full bg-[#a8d8be]"
                style={{ width: `${Math.round((Number(weights.education) || 0.1) * 100)}%` }}
              />
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              {[
                { label: "Required skills", weight: weights.skills, dot: "bg-brand" },
                { label: "Semantic similarity", weight: weights.semantic, dot: "bg-brand-accent" },
                { label: "Experience", weight: weights.experience, dot: "bg-brand-periwinkle" },
                { label: "Education", weight: weights.education, dot: "bg-[#a8d8be]" },
              ].map((item) => (
                <div
                  key={item.label}
                  className="rounded-lg border border-line bg-surface-subtle/50 px-3 py-2 flex items-center justify-between gap-2 text-xs"
                >
                  <span className="inline-flex items-center gap-1.5 text-ink-secondary font-medium min-w-0">
                    <span className={`h-2 w-2 rounded-full shrink-0 ${item.dot}`} aria-hidden="true" />
                    <span className="truncate">{item.label}</span>
                  </span>
                  <span className="font-semibold text-ink tabular-nums">
                    {formatWeightPercent(item.weight)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>

        <div className="flex flex-col sm:flex-row lg:flex-col items-stretch sm:items-center lg:items-end gap-2 shrink-0">
          {canRunScreening ? (
            <Button
              type="button"
              variant="primary"
              disabled={buttonDisabled}
              loading={running}
              loadingLabel="Running screening..."
              onClick={onRunScreening}
            >
              {hasExistingRun || staleness.isStale ? (
                <FiRefreshCw className="h-4 w-4" aria-hidden="true" />
              ) : (
                <FiPlay className="h-4 w-4" aria-hidden="true" />
              )}
              {hasExistingRun || staleness.isStale ? "Re-run screening" : "Start screening"}
            </Button>
          ) : (
            <Badge variant="neutral">
              {isSuspended ? "Suspended organization" : "Read-only role"}
            </Badge>
          )}

          {resumesLoaded && (
            <p className="text-xs text-ink-muted tabular-nums sm:text-right">
              <span className="font-semibold text-ink">{eligibleResumesCount}</span>{" "}
              completed {eligibleResumesCount === 1 ? "resume" : "resumes"} eligible
              {excludedCount > 0 && (
                <span> · {excludedCount} excluded (queued, processing, or failed)</span>
              )}
            </p>
          )}
        </div>
      </div>

      {running && (
        <GlobalNoticeBanner
          variant="info"
          title="Computing hybrid_v2 scores"
          message="Evaluating skills, experience, education, and semantic similarity for all completed resumes. This may take a few seconds while the embedding model runs."
        />
      )}

      {staleness.isStale && !running && (
        <GlobalNoticeBanner
          variant="warning"
          title="Screening results are out of date"
          message={staleness.reason}
        />
      )}

      {noEligibleResumes && !running && (
        <div className="rounded-lg border border-line bg-surface-subtle/60 px-4 py-3 text-xs text-ink-secondary flex items-start gap-2.5">
          <FiInfo className="h-4 w-4 text-ink-muted mt-0.5 shrink-0" aria-hidden="true" />
          <p className="leading-relaxed">
            {totalResumesCount === 0
              ? "Upload and process at least one PDF or DOCX resume before starting screening."
              : "No resumes have completed extraction yet. Only resumes with status Completed are eligible for scoring."}
          </p>
        </div>
      )}

      {!canRunScreening && !isSuspended && (
        <p className="text-xs text-ink-muted">
          Viewers can inspect completed screening results, filter candidates, and export a session shortlist CSV. Starting a new scoring run requires recruiter, admin, or owner permissions.
        </p>
      )}

      {runSuccessNotice && (
        <GlobalNoticeBanner
          variant="success"
          title="Screening completed"
          message={runSuccessNotice}
          onDismiss={onDismissSuccess}
        />
      )}

      {runError && (
        <GlobalNoticeBanner
          variant="error"
          title="Screening could not be completed"
          message={runError}
          onDismiss={onDismissError}
        />
      )}

      <span role="status" aria-live="polite" className="sr-only">
        {running
          ? "Running AI candidate screening."
          : runSuccessNotice || runError || ""}
      </span>

      {hasExistingRun && !staleness.isStale && !running && (
        <div className="flex items-center gap-1.5 text-xs text-success-text">
          <FiCheckCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span>Latest scoring run is up to date with current job and resume records.</span>
        </div>
      )}
    </div>
  );
}
