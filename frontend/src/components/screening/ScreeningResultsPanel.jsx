import { Fragment, useMemo, useState } from "react";
import { toast } from "sonner";
import {
  LuChevronDown,
  LuCircleCheck,
  LuDownload,
  LuEye,
  LuFileText,
  LuFilter,
  LuRotateCcw,
  LuSearch,
  LuTriangleAlert,
  LuX,
} from "react-icons/lu";
import { extractApiError } from "../../api/errorMessage.js";
import { upsertCandidateDecision } from "../../api/decisionsApi.js";
import {
  EDUCATION_LEVEL_OPTIONS,
  formatExperienceRequirement,
  formatJobDate,
  formatJobEducationLabel,
} from "../../utils/jobDomain.js";
import {
  formatResumeEducation,
  formatResumeExperience,
} from "../../utils/resumeDomain.js";
import { canWriteJobs } from "../../utils/rolePermissions.js";
import { downloadShortlistCsv } from "../../utils/screeningCsv.js";
import {
  CANDIDATE_STAGE_OPTIONS,
  CANONICAL_WEIGHT_COMPONENTS,
  DEFAULT_SCREENING_FILTERS,
  SORT_OPTIONS,
  collectAvailableMatchedSkills,
  filterAndSortScoredResults,
  formatScoreValue,
  formatWeightPercent,
  getScoreTier,
  getSelectedResults,
  toRawNumericScore,
} from "../../utils/screeningDomain.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Badge from "../ui/Badge.jsx";
import Button from "../ui/Button.jsx";
import EmptyState from "../ui/EmptyState.jsx";
import Input from "../ui/Input.jsx";
import Select from "../ui/Select.jsx";

function getCandidateInitials(name, filename) {
  const source = typeof name === "string" && name.trim() ? name.trim() : filename || "C";
  const parts = source.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }
  return source.slice(0, 2).toUpperCase();
}

function getRankBadgeClass(rank) {
  if (rank === 1) {
    return "bg-[#111111] text-white border-[#111111] font-semibold";
  }
  if (rank <= 3) {
    return "bg-[#f2f2ee] text-[#111111] border-[#d8d8d2] font-semibold";
  }
  return "bg-[#fafaf8] text-[#6b6b6b] border-[#e6e6e1] font-medium";
}

function ComponentScoreBar({ label, score, weight }) {
  const numeric = Number.isFinite(Number(score)) ? Math.min(100, Math.max(0, Number(score))) : 0;

  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between gap-2 text-xs">
        <span className="font-medium text-ink-secondary">
          {label}{" "}
          <span className="text-ink-muted font-normal">
            ({formatWeightPercent(weight)})
          </span>
        </span>
        <span className="font-semibold text-[#111111] tabular-nums">
          {formatScoreValue(score)} / 100
        </span>
      </div>
      <div
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(numeric)}
        aria-label={`${label} score ${formatScoreValue(score)} out of 100`}
        className="h-1.5 w-full rounded-full bg-[#f0f0ec] overflow-hidden"
      >
        <div
          className="h-full rounded-full bg-[#111111] transition-[width] duration-300 ease-[var(--ease-out)]"
          style={{ width: `${numeric}%` }}
        />
      </div>
    </div>
  );
}

function getStageOption(stage) {
  return (
    CANDIDATE_STAGE_OPTIONS.find((opt) => opt.value === stage)
    ?? CANDIDATE_STAGE_OPTIONS[0]
  );
}

function CandidateStageControl({
  jobId,
  resumeId,
  candidateLabel,
  decision,
  canEdit,
  onDecisionUpdated,
}) {
  const [saving, setSaving] = useState(false);
  const currentStage = decision?.stage || "unreviewed";
  const stageMeta = getStageOption(currentStage);

  if (!canEdit) {
    return <Badge variant={stageMeta.badgeVariant}>{stageMeta.label}</Badge>;
  }

  async function handleStageChange(event) {
    const nextStage = event.target.value;
    if (nextStage === currentStage || saving) return;
    setSaving(true);
    try {
      const saved = await upsertCandidateDecision(jobId, resumeId, {
        stage: nextStage,
        notes: decision?.notes ?? null,
      });
      onDecisionUpdated?.(saved);
      const nextMeta = getStageOption(nextStage);
      toast.success(`Updated stage to ${nextMeta.label}.`);
    } catch (error) {
      const parsed = extractApiError(error, "Unable to update candidate stage.");
      toast.error(parsed.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <select
      aria-label={`Hiring stage for ${candidateLabel}`}
      value={currentStage}
      disabled={saving}
      onChange={handleStageChange}
      className="h-7 rounded-full border border-[#e2e2dc] bg-white px-2.5 text-[11px] font-medium text-[#111111] hover:border-[#bdbdb5] focus:border-[#111111] focus:outline-none disabled:opacity-60"
    >
      {CANDIDATE_STAGE_OPTIONS.map((opt) => (
        <option key={opt.value} value={opt.value}>
          {opt.label}
        </option>
      ))}
    </select>
  );
}

function CandidateNotesPanel({
  jobId,
  resumeId,
  decision,
  canEdit,
  onDecisionUpdated,
}) {
  const [notesDraft, setNotesDraft] = useState(null);
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const currentStage = decision?.stage || "unreviewed";
  const savedNotes = decision?.notes || "";
  const displayedNotes = notesDraft ?? savedNotes;
  const dirty = notesDraft !== null && notesDraft !== savedNotes;

  async function handleSaveNotes() {
    if (!canEdit || saving) return;
    setSaving(true);
    setErrorMsg("");
    try {
      const saved = await upsertCandidateDecision(jobId, resumeId, {
        stage: currentStage,
        notes: displayedNotes,
      });
      setNotesDraft(null);
      onDecisionUpdated?.(saved);
      toast.success("Recruiter notes saved.");
    } catch (error) {
      const parsed = extractApiError(error, "Unable to save recruiter notes.");
      setErrorMsg(parsed.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="pt-3 border-t border-[#ededeb] space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h5 className="text-xs font-semibold text-[#111111]">Recruiter notes</h5>
        {decision?.updated_by_name && (
          <span className="text-[11px] text-ink-muted">
            Last updated by {decision.updated_by_name}
          </span>
        )}
      </div>

      {errorMsg && (
        <p className="text-xs text-danger-text">{errorMsg}</p>
      )}

      {canEdit ? (
        <div className="space-y-2">
          <textarea
            rows={2}
            maxLength={2000}
            value={displayedNotes}
            disabled={saving}
            placeholder="Add interview feedback, screening notes, or follow-ups..."
            onChange={(event) => {
              setNotesDraft(event.target.value);
              setErrorMsg("");
            }}
            className="w-full rounded-lg border border-[#e2e2dc] bg-[#fafaf8] focus:bg-white px-3 py-2 text-xs text-ink placeholder:text-ink-muted focus:border-[#111111] focus:outline-none"
          />
          <div className="flex justify-end gap-2">
            {dirty && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                disabled={saving}
                onClick={() => {
                  setNotesDraft(null);
                  setErrorMsg("");
                }}
              >
                Cancel
              </Button>
            )}
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={!dirty || saving}
              loading={saving}
              loadingLabel="Saving..."
              onClick={handleSaveNotes}
            >
              Save notes
            </Button>
          </div>
        </div>
      ) : (
        <p className="text-xs text-ink-secondary whitespace-pre-wrap break-words">
          {savedNotes || "No recruiter notes recorded yet."}
        </p>
      )}
    </div>
  );
}

function CandidateBreakdown({
  jobId,
  result,
  weights,
  decision,
  canEditDecisions,
  onDecisionUpdated,
}) {
  const matched = Array.isArray(result.matched_skills) ? result.matched_skills : [];
  const missing = Array.isArray(result.missing_skills) ? result.missing_skills : [];
  const parseWarnings = Array.isArray(result.parse_warnings)
    ? result.parse_warnings.filter((w) => typeof w === "string" && w.trim())
    : [];

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 p-4 sm:p-5 bg-[#fafaf8] border-t border-[#e6e6e1]">
      <div className="rounded-[14px] border border-[#e6e6e1] bg-white p-4 space-y-3.5">
        <h4 className="text-xs font-semibold text-[#111111]">Component score breakdown</h4>
        <div className="space-y-3">
          <ComponentScoreBar
            label="Required skills"
            score={result.skills_score}
            weight={weights?.skills}
          />
          <ComponentScoreBar
            label="Experience"
            score={result.experience_score}
            weight={weights?.experience}
          />
          <ComponentScoreBar
            label="Education"
            score={result.education_score}
            weight={weights?.education}
          />
          <ComponentScoreBar
            label="Semantic similarity"
            score={result.semantic_score}
            weight={weights?.semantic}
          />
        </div>
        {parseWarnings.length > 0 && (
          <div className="rounded-xl border border-warning-border bg-warning-bg px-3 py-2.5 text-xs text-warning-text space-y-1">
            <p className="inline-flex items-center gap-1.5 font-semibold">
              <LuTriangleAlert className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              Extraction warnings ({parseWarnings.length})
            </p>
            <ul className="list-disc pl-5 space-y-0.5 text-[11.5px]">
              {parseWarnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
            <p className="text-[11px] opacity-90">
              Review extracted details manually; warnings indicate parsing limitations, not candidate suitability.
            </p>
          </div>
        )}
      </div>

      <div className="rounded-[14px] border border-[#e6e6e1] bg-white p-4 space-y-4">
        <div className="space-y-2.5">
          <h4 className="text-xs font-semibold text-[#111111]">Skill match evidence</h4>
          {matched.length === 0 && missing.length === 0 ? (
            <p className="text-xs text-ink-muted">
              This job posting has no required skills listed; skills score defaults to 100.0.
            </p>
          ) : (
            <div className="space-y-3">
              <div>
                <p className="text-[11px] font-semibold text-ink-muted mb-1.5">
                  Matched ({matched.length})
                </p>
                {matched.length === 0 ? (
                  <p className="text-xs text-ink-muted">None of the job&apos;s required skills were matched.</p>
                ) : (
                  <ul className="flex flex-wrap gap-1.5">
                    {matched.map((skill) => (
                      <li key={skill} className="max-w-full">
                        <Badge variant="success" className="max-w-full rounded-full whitespace-normal break-words">
                          {skill}
                        </Badge>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div>
                <p className="text-[11px] font-semibold text-ink-muted mb-1.5">
                  Missing ({missing.length})
                </p>
                {missing.length === 0 ? (
                  <p className="text-xs text-[#047857] font-medium">All listed required skills were matched.</p>
                ) : (
                  <ul className="flex flex-wrap gap-1.5">
                    {missing.map((skill) => (
                      <li key={skill} className="max-w-full">
                        <Badge variant="warning" className="max-w-full rounded-full whitespace-normal break-words">
                          {skill}
                        </Badge>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          )}
        </div>

        <dl className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-3 border-t border-[#ededeb] text-xs">
          <div>
            <dt className="font-semibold text-ink-muted">Experience evidence</dt>
            <dd className="mt-0.5 text-[#111111]">
              Relevant: {formatResumeExperience(result.experience_years)}
            </dd>
            {typeof result.total_experience_years === "number"
              && Number.isFinite(result.total_experience_years)
              && result.total_experience_years !== result.experience_years && (
              <dd className="text-ink-muted">
                Total work history: {formatResumeExperience(result.total_experience_years)}
              </dd>
            )}
            <dd className="text-ink-muted">
              Job requirement: {formatExperienceRequirement(result.required_experience_years)}
            </dd>
          </div>
          <div>
            <dt className="font-semibold text-ink-muted">Education evidence</dt>
            <dd className="mt-0.5 text-[#111111]">
              Candidate: {formatResumeEducation(result.education_level, result.education_in_progress)}
            </dd>
            <dd className="text-ink-muted">
              Job requirement: {formatJobEducationLabel(result.required_education_level)}
            </dd>
          </div>
        </dl>

        <CandidateNotesPanel
          jobId={jobId}
          resumeId={result.resume_id}
          decision={decision}
          canEdit={canEditDecisions}
          onDecisionUpdated={onDecisionUpdated}
        />
      </div>
    </div>
  );
}

export default function ScreeningResultsPanel({
  jobId,
  jobTitle,
  run,
  isStale = false,
  isViewingHistorical = false,
  runHistory = [],
  selectedRunId = null,
  onSelectRunId,
  reviewedByResumeId,
  decisionsByResumeId = null,
  orgContext = null,
  onDecisionUpdated,
  selectedIds,
  onToggleSelect,
  onSelectMany,
  onClearSelection,
  onInspectResume,
}) {
  const [filters, setFilters] = useState(DEFAULT_SCREENING_FILTERS);
  const [expandedIds, setExpandedIds] = useState(() => new Set());
  const [exportError, setExportError] = useState("");
  const canEditDecisions = canWriteJobs(orgContext);

  const results = useMemo(
    () => (Array.isArray(run?.results) ? run.results : []),
    [run],
  );

  const availableMatchedSkills = useMemo(
    () => collectAvailableMatchedSkills(results),
    [results],
  );

  const stageCounts = useMemo(() => {
    const counts = {
      all: results.length,
      unreviewed: 0,
      shortlisted: 0,
      interview: 0,
      hired: 0,
      rejected: 0,
    };
    for (const row of results) {
      const stage = decisionsByResumeId?.get(row.resume_id)?.stage || "unreviewed";
      if (stage in counts) counts[stage] += 1;
    }
    return counts;
  }, [results, decisionsByResumeId]);

  const visibleResults = useMemo(
    () =>
      filterAndSortScoredResults(results, filters, {
        reviewedByResumeId,
        decisionsByResumeId,
      }),
    [results, filters, reviewedByResumeId, decisionsByResumeId],
  );

  const selectedResults = useMemo(
    () => getSelectedResults(results, selectedIds),
    [results, selectedIds],
  );

  const hasActiveFilters =
    Boolean(filters.query.trim())
    || Boolean(String(filters.minScore).trim())
    || filters.educationLevel !== "all"
    || filters.skillsReview !== "all"
    || filters.stage !== "all"
    || Boolean(filters.matchedSkill)
    || filters.sortBy !== "rank";

  const isCustomSort = filters.sortBy !== "rank";

  function updateFilter(key, value) {
    setFilters((prev) => ({ ...prev, [key]: value }));
  }

  function handleResetFilters() {
    setFilters(DEFAULT_SCREENING_FILTERS);
  }

  function handleToggleExpand(resumeId) {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (next.has(resumeId)) {
        next.delete(resumeId);
      } else {
        next.add(resumeId);
      }
      return next;
    });
  }

  function handleExportCsv() {
    setExportError("");

    if (selectedResults.length === 0) {
      setExportError("Select at least one candidate row before exporting a shortlist CSV.");
      return;
    }

    const exported = downloadShortlistCsv(selectedResults, {
      jobId,
      jobTitle,
      decisionsByResumeId,
    });
    if (exported) {
      toast.success(
        `Exported ${selectedResults.length} shortlisted ${selectedResults.length === 1 ? "candidate" : "candidates"} to CSV.`,
      );
    }
  }

  const allVisibleSelected =
    visibleResults.length > 0
    && visibleResults.every((row) => selectedIds.has(row.resume_id));

  return (
    <div className="space-y-4">
      {/* Run Metadata & Shortlist Toolbar */}
      <div className="surface-card rounded-[16px] overflow-hidden">
        <div className="px-5 py-3.5 border-b border-line flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div className="space-y-0.5 min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-semibold text-[#111111]">Ranked candidate evaluation</h3>
              {isViewingHistorical && (
                <Badge variant="info">
                  Historical
                </Badge>
              )}
              {isStale && (
                <Badge variant="warning" icon={LuTriangleAlert}>
                  Outdated
                </Badge>
              )}
            </div>
            <p className="text-xs text-ink-muted tabular-nums">
              <span className="font-mono text-ink-secondary">Run #{run.id}</span> ·{" "}
              <span className="font-mono text-ink-secondary">{run.method}</span> · Generated{" "}
              {formatJobDate(run.created_at)} · {results.length} scored{" "}
              {results.length === 1 ? "resume" : "resumes"} ·{" "}
              {CANONICAL_WEIGHT_COMPONENTS.map((comp) => `${comp.shortLabel} ${formatWeightPercent(run.weights?.[comp.key])}`).join(" · ")}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            {Array.isArray(runHistory) && runHistory.length > 0 && onSelectRunId && (
              <Select
                aria-label="Select scoring run history"
                value={String(selectedRunId ?? run.id)}
                onChange={(event) => onSelectRunId(event.target.value)}
                className="min-h-9 min-w-[200px] rounded-full! border-[#e2e2dc]! bg-[#fafaf8]! text-xs!"
              >
                {runHistory.map((item, idx) => (
                  <option key={item.id} value={String(item.id)}>
                    Run #{item.id}
                    {idx === 0 ? " (Latest)" : ""}
                    {item.is_stale && idx === 0 ? " · Outdated" : ""}
                    {` · ${formatJobDate(item.created_at)}`}
                  </option>
                ))}
              </Select>
            )}
            <Button
              type="button"
              variant={selectedResults.length > 0 ? "primary" : "secondary"}
              size="sm"
              onClick={handleExportCsv}
              className={`min-h-9 rounded-full! font-medium px-4 shadow-none! ${
                selectedResults.length > 0
                  ? "bg-[#111111]! hover:bg-black! border-transparent! text-white!"
                  : "border-[#e2e2dc]! bg-white! hover:bg-[#f7f7f5]! text-[#111111]!"
              }`}
            >
              <LuDownload className="h-3.5 w-3.5" aria-hidden="true" />
              Export shortlist CSV ({selectedResults.length})
            </Button>
          </div>
        </div>

        {isViewingHistorical && onSelectRunId && (
          <div className="px-5 py-2.5 border-b border-info-border bg-info-bg/50 flex flex-wrap items-center justify-between gap-2 text-xs text-info-text">
            <span>
              Viewing historical scoring run #{run.id}. Switch back to inspect the latest run.
            </span>
            <button
              type="button"
              onClick={() => onSelectRunId(null)}
              className="font-semibold underline underline-offset-2"
            >
              Return to latest run
            </button>
          </div>
        )}

        {/* Session Shortlist Info Bar */}
        <div
          className={`px-5 py-2.5 border-b border-line flex flex-wrap items-center justify-between gap-2 text-xs transition-colors ${
            selectedResults.length > 0
              ? "bg-[#f2f2ee] border-[#d8d8d2]"
              : "bg-[#fafaf8]"
          }`}
        >
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-[#111111] tabular-nums">
              Session shortlist: {selectedResults.length} selected
            </span>
            <span className="text-ink-muted">
              {selectedResults.length > 0
                ? "Ready for CSV export."
                : "Select candidate rows below to export a shortlist CSV."}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            {visibleResults.length > 0 && (
              <button
                type="button"
                onClick={() =>
                  onSelectMany?.(
                    visibleResults.map((row) => row.resume_id),
                    !allVisibleSelected,
                  )
                }
                className="font-semibold text-[#111111] hover:underline underline-offset-2 min-h-8 px-1"
              >
                {allVisibleSelected ? "Unselect visible" : "Select visible"}
              </button>
            )}
            {selectedResults.length > 0 && (
              <button
                type="button"
                onClick={() => onClearSelection?.()}
                className="font-semibold text-ink-secondary hover:text-[#111111] min-h-8 px-1"
              >
                Clear shortlist
              </button>
            )}
          </div>
        </div>

        {exportError && (
          <div className="px-5 pt-4">
            <GlobalNoticeBanner
              variant="warning"
              message={exportError}
              onDismiss={() => setExportError("")}
            />
          </div>
        )}

        {/* Filter & Sort Controls */}
        <div className="px-5 py-3.5 border-b border-line space-y-3" aria-label="Filter and sort scored candidates">
          <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter by hiring stage">
            {[
              { value: "all", label: `All stages (${stageCounts.all})` },
              ...CANDIDATE_STAGE_OPTIONS.map((opt) => ({
                value: opt.value,
                label: `${opt.label} (${stageCounts[opt.value] ?? 0})`,
              })),
            ].map((pill) => {
              const active = filters.stage === pill.value;
              return (
                <button
                  key={pill.value}
                  type="button"
                  aria-pressed={active}
                  onClick={() => updateFilter("stage", pill.value)}
                  className={`rounded-full border px-2.5 py-1 text-xs font-medium transition-colors tabular-nums ${
                    active
                      ? "border-[#111111] bg-[#111111] text-white"
                      : "border-[#e2e2dc] bg-white text-ink-secondary hover:bg-[#fafaf8]"
                  }`}
                >
                  {pill.label}
                </button>
              );
            })}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5">
            <div className="sm:col-span-2">
              <label htmlFor="screening-search" className="block text-[11px] font-semibold text-ink-muted mb-1">
                Search candidate or skill
              </label>
              <Input
                id="screening-search"
                type="search"
                value={filters.query}
                onChange={(event) => updateFilter("query", event.target.value)}
                leadingIcon={LuSearch}
                placeholder="Name, filename, or skill..."
                className="min-h-9 rounded-[10px]! border-[#e2e2dc]! bg-[#fafaf8]! focus:bg-white!"
                trailingAction={
                  filters.query ? (
                    <button
                      type="button"
                      onClick={() => updateFilter("query", "")}
                      aria-label="Clear candidate search"
                      className="min-h-8 min-w-8 inline-flex items-center justify-center rounded-md text-ink-muted hover:text-[#111111]"
                    >
                      <LuX className="h-4 w-4" aria-hidden="true" />
                    </button>
                  ) : null
                }
              />
            </div>

            <div>
              <label htmlFor="screening-min-score" className="block text-[11px] font-semibold text-ink-muted mb-1">
                Min overall score
              </label>
              <Input
                id="screening-min-score"
                type="number"
                inputMode="decimal"
                min={0}
                max={100}
                step={1}
                placeholder="0 – 100"
                value={filters.minScore}
                onChange={(event) => updateFilter("minScore", event.target.value)}
                className="min-h-9 rounded-[10px]! border-[#e2e2dc]! bg-[#fafaf8]! focus:bg-white!"
              />
            </div>

            <div>
              <label htmlFor="screening-education-filter" className="block text-[11px] font-semibold text-ink-muted mb-1">
                Education level
              </label>
              <Select
                id="screening-education-filter"
                value={filters.educationLevel}
                onChange={(event) => updateFilter("educationLevel", event.target.value)}
                className="min-h-9 rounded-[10px]! border-[#e2e2dc]! bg-[#fafaf8]! focus:bg-white!"
              >
                <option value="all">All levels</option>
                {EDUCATION_LEVEL_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
                <option value="not_extracted">Not extracted</option>
              </Select>
            </div>

            <div>
              <label htmlFor="screening-matched-skill" className="block text-[11px] font-semibold text-ink-muted mb-1">
                Matched skill
              </label>
              <Select
                id="screening-matched-skill"
                value={filters.matchedSkill}
                disabled={availableMatchedSkills.length === 0}
                onChange={(event) => updateFilter("matchedSkill", event.target.value)}
                className="min-h-9 rounded-[10px]! border-[#e2e2dc]! bg-[#fafaf8]! focus:bg-white!"
              >
                <option value="">All skills</option>
                {availableMatchedSkills.map((skill) => (
                  <option key={skill} value={skill}>
                    {skill}
                  </option>
                ))}
              </Select>
            </div>

            <div>
              <label htmlFor="screening-review-filter" className="block text-[11px] font-semibold text-ink-muted mb-1">
                Skills review
              </label>
              <Select
                id="screening-review-filter"
                value={filters.skillsReview}
                disabled={!(reviewedByResumeId instanceof Map)}
                onChange={(event) => updateFilter("skillsReview", event.target.value)}
                className="min-h-9 rounded-[10px]! border-[#e2e2dc]! bg-[#fafaf8]! focus:bg-white!"
              >
                <option value="all">All resumes</option>
                <option value="reviewed">Reviewed only</option>
                <option value="unreviewed">Unreviewed only</option>
              </Select>
            </div>
          </div>

          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-0.5">
            <div className="flex flex-wrap items-center gap-2 text-xs text-ink-muted">
              <span role="status" aria-live="polite" className="tabular-nums font-medium text-ink-secondary">
                Showing {visibleResults.length} of {results.length} scored{" "}
                {results.length === 1 ? "candidate" : "candidates"}
              </span>
              {isCustomSort && (
                <Badge variant="info">
                  View sorted separately — official rank badges preserved
                </Badge>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <div className="flex items-center gap-2">
                <label htmlFor="screening-sort-by" className="sr-only">
                  Sort view
                </label>
                <Select
                  id="screening-sort-by"
                  value={filters.sortBy}
                  onChange={(event) => updateFilter("sortBy", event.target.value)}
                  className="min-w-[205px] min-h-9 rounded-[10px]! border-[#e2e2dc]! bg-[#fafaf8]! focus:bg-white!"
                >
                  {SORT_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </Select>
              </div>

              {hasActiveFilters && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={handleResetFilters}
                  className="rounded-full!"
                >
                  <LuRotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                  Reset filters
                </Button>
              )}
            </div>
          </div>

          {hasActiveFilters && (
            <div className="flex flex-wrap items-center gap-2 pt-0.5 text-xs" aria-label="Active screening filters">
              {filters.query.trim() && (
                <button
                  type="button"
                  onClick={() => updateFilter("query", "")}
                  className="inline-flex items-center gap-1.5 rounded-full border border-[#e6e6e1] bg-[#f7f7f5] px-2.5 py-1 text-xs font-medium text-ink-secondary hover:bg-[#f0f0ec] transition-colors"
                >
                  <span>Query: &ldquo;{filters.query.trim()}&rdquo;</span>
                  <LuX className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
                </button>
              )}

              {Boolean(String(filters.minScore).trim()) && (
                <button
                  type="button"
                  onClick={() => updateFilter("minScore", "")}
                  className="inline-flex items-center gap-1.5 rounded-full border border-[#e6e6e1] bg-[#f7f7f5] px-2.5 py-1 text-xs font-medium text-ink-secondary hover:bg-[#f0f0ec] transition-colors tabular-nums"
                >
                  <span>Min score: ≥{String(filters.minScore).trim()}</span>
                  <LuX className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
                </button>
              )}

              {filters.educationLevel !== "all" && (
                <button
                  type="button"
                  onClick={() => updateFilter("educationLevel", "all")}
                  className="inline-flex items-center gap-1.5 rounded-full border border-[#e6e6e1] bg-[#f7f7f5] px-2.5 py-1 text-xs font-medium text-ink-secondary hover:bg-[#f0f0ec] transition-colors"
                >
                  <span>
                    Education:{" "}
                    {filters.educationLevel === "not_extracted"
                      ? "Not extracted"
                      : formatJobEducationLabel(filters.educationLevel)}
                  </span>
                  <LuX className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
                </button>
              )}

              {Boolean(filters.matchedSkill) && (
                <button
                  type="button"
                  onClick={() => updateFilter("matchedSkill", "")}
                  className="inline-flex items-center gap-1.5 rounded-full border border-[#e6e6e1] bg-[#f7f7f5] px-2.5 py-1 text-xs font-medium text-ink-secondary hover:bg-[#f0f0ec] transition-colors"
                >
                  <span>Matched skill: {filters.matchedSkill}</span>
                  <LuX className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
                </button>
              )}

              {filters.skillsReview !== "all" && (
                <button
                  type="button"
                  onClick={() => updateFilter("skillsReview", "all")}
                  className="inline-flex items-center gap-1.5 rounded-full border border-[#e6e6e1] bg-[#f7f7f5] px-2.5 py-1 text-xs font-medium text-ink-secondary hover:bg-[#f0f0ec] transition-colors"
                >
                  <span>
                    Skills review:{" "}
                    {filters.skillsReview === "reviewed" ? "Reviewed only" : "Unreviewed only"}
                  </span>
                  <LuX className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
                </button>
              )}

              {filters.stage !== "all" && (
                <button
                  type="button"
                  onClick={() => updateFilter("stage", "all")}
                  className="inline-flex items-center gap-1.5 rounded-full border border-[#e6e6e1] bg-[#f7f7f5] px-2.5 py-1 text-xs font-medium text-ink-secondary hover:bg-[#f0f0ec] transition-colors"
                >
                  <span>Stage: {getStageOption(filters.stage).label}</span>
                  <LuX className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
                </button>
              )}

              {filters.sortBy !== "rank" && (
                <button
                  type="button"
                  onClick={() => updateFilter("sortBy", "rank")}
                  className="inline-flex items-center gap-1.5 rounded-full border border-[#e6e6e1] bg-[#f7f7f5] px-2.5 py-1 text-xs font-medium text-ink-secondary hover:bg-[#f0f0ec] transition-colors"
                >
                  <span>
                    Sort:{" "}
                    {SORT_OPTIONS.find((opt) => opt.value === filters.sortBy)?.label ?? filters.sortBy}
                  </span>
                  <LuX className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
                </button>
              )}

              <button
                type="button"
                onClick={handleResetFilters}
                className="text-xs font-semibold text-danger-text hover:underline px-1.5 py-1"
              >
                Clear filters
              </button>
            </div>
          )}
        </div>

        {/* Results Body */}
        {results.length === 0 ? (
          <EmptyState
            icon={LuFilter}
            title="No scored candidates in this run"
            description="The scoring run returned zero candidate rows."
            className="border-0 shadow-none rounded-none"
          />
        ) : visibleResults.length === 0 ? (
          <EmptyState
            icon={LuSearch}
            title="No candidates match your filters"
            description="Adjust or reset your search, score threshold, or skill filters to view all scored candidates."
            action={
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={handleResetFilters}
                className="rounded-full! border-[#e2e2dc]! bg-white! hover:bg-[#f7f7f5]! text-[#111111]! font-medium px-4 shadow-none!"
              >
                Reset filters
              </Button>
            }
            className="border-0 shadow-none rounded-none"
          />
        ) : (
          <>
            {/* Desktop table view */}
            <div className="hidden md:block overflow-x-auto">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col" className="w-11 text-center">
                      <label className="inline-flex items-center justify-center cursor-pointer">
                        <input
                          type="checkbox"
                          checked={allVisibleSelected}
                          onChange={() =>
                            onSelectMany?.(
                              visibleResults.map((row) => row.resume_id),
                              !allVisibleSelected,
                            )
                          }
                          aria-label="Select all visible candidates"
                          className="h-4 w-4 rounded border-line-control accent-[#111111]"
                        />
                      </label>
                    </th>
                    <th scope="col" className="w-16 whitespace-nowrap">Rank</th>
                    <th scope="col" className="min-w-[220px]">Candidate</th>
                    <th scope="col" className="min-w-[168px] whitespace-nowrap">Match score</th>
                    <th scope="col" className="min-w-[220px]">Required skills</th>
                    <th scope="col" className="text-right whitespace-nowrap">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleResults.map((result) => {
                    const isSelected = selectedIds.has(result.resume_id);
                    const isExpanded = expandedIds.has(result.resume_id);
                    const isReviewed = Boolean(reviewedByResumeId?.get(result.resume_id));
                    const decision = decisionsByResumeId?.get(result.resume_id) ?? null;
                    const displayName = result.candidate_name || result.filename;
                    const breakdownId = `score-breakdown-${result.resume_id}`;
                    const matchedSkills = Array.isArray(result.matched_skills)
                      ? result.matched_skills
                      : [];
                    const missingSkills = Array.isArray(result.missing_skills)
                      ? result.missing_skills
                      : [];

                    const parseWarnings = Array.isArray(result.parse_warnings)
                      ? result.parse_warnings.filter((w) => typeof w === "string" && w.trim())
                      : [];
                    const numericScore = toRawNumericScore(result.overall_score) ?? 0;
                    const scoreTier = getScoreTier(result.overall_score);
                    const scoreBarColor =
                      scoreTier === "high"
                        ? "bg-[#059669]"
                        : scoreTier === "medium"
                          ? "bg-[#111111]"
                          : "bg-[#a8a8a2]";

                    return (
                      <Fragment key={result.resume_id}>
                        <tr
                          className={`group transition-colors align-middle ${
                            isSelected
                              ? "bg-[#f7f7f5] hover:bg-[#f2f2ee]"
                              : "hover:bg-[#fafaf8]"
                          }`}
                        >
                          <td className="text-center">
                            <label className="inline-flex items-center justify-center p-1.5 cursor-pointer">
                              <input
                                type="checkbox"
                                checked={isSelected}
                                onChange={() => onToggleSelect?.(result.resume_id)}
                                aria-label={`Select ${displayName} for shortlist`}
                                className="h-4 w-4 rounded border-line-control accent-[#111111]"
                              />
                            </label>
                          </td>

                          <td className="whitespace-nowrap">
                            <span
                              className={`inline-flex min-w-[34px] items-center justify-center rounded-full border px-2 py-0.5 text-xs tabular-nums ${getRankBadgeClass(result.rank)}`}
                            >
                              #{result.rank}
                            </span>
                          </td>

                          <td>
                            <div className="flex items-center gap-3 min-w-0">
                              <span
                                className="h-8 w-8 rounded-[10px] bg-[#f7f7f5] border border-[#e6e6e1] text-[#111111] font-display text-xs font-semibold flex items-center justify-center shrink-0"
                                aria-hidden="true"
                              >
                                {getCandidateInitials(result.candidate_name, result.filename)}
                              </span>
                              <div className="min-w-0 space-y-0.5">
                                <div className="flex items-center gap-1.5 min-w-0">
                                  <p className="text-[13.5px] font-semibold text-[#111111] truncate">
                                    {result.candidate_name || (
                                      <span className="text-ink-secondary font-medium">
                                        Name not extracted
                                      </span>
                                    )}
                                  </p>
                                  {isReviewed && (
                                    <Badge variant="success" icon={LuCircleCheck} className="shrink-0">
                                      Reviewed
                                    </Badge>
                                  )}
                                  {parseWarnings.length > 0 && (
                                    <span title={parseWarnings.join(" • ")} className="shrink-0">
                                      <Badge variant="warning" icon={LuTriangleAlert}>
                                        {parseWarnings.length === 1 ? "1 warning" : `${parseWarnings.length} warnings`}
                                      </Badge>
                                    </span>
                                  )}
                                </div>
                                <p
                                  title={result.filename}
                                  className="inline-flex items-center gap-1 text-[11.5px] text-[#7c7c79] max-w-[220px]"
                                >
                                  <LuFileText className="h-3 w-3 shrink-0" aria-hidden="true" />
                                  <span className="truncate">{result.filename}</span>
                                </p>
                                <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                                  <CandidateStageControl
                                    jobId={jobId}
                                    resumeId={result.resume_id}
                                    candidateLabel={displayName}
                                    decision={decision}
                                    canEdit={canEditDecisions}
                                    onDecisionUpdated={onDecisionUpdated}
                                  />
                                  {decision?.notes && (
                                    <Badge variant="neutral">Has notes</Badge>
                                  )}
                                </div>
                              </div>
                            </div>
                          </td>

                          <td className="whitespace-nowrap">
                            <div className="space-y-1.5 w-[144px]">
                              <div className="flex items-baseline justify-between gap-2">
                                <p
                                  className="text-[15px] font-semibold font-display text-[#111111] tabular-nums leading-none"
                                  aria-label={`Overall score ${formatScoreValue(result.overall_score)} out of 100`}
                                >
                                  {formatScoreValue(result.overall_score)}
                                </p>
                                <span className="text-[10.5px] text-[#8a8a85] tabular-nums">/ 100</span>
                              </div>
                              <div
                                className="h-1.5 w-full rounded-full bg-[#f0f0ec] overflow-hidden"
                                aria-hidden="true"
                              >
                                <div
                                  className={`h-full rounded-full transition-[width] duration-300 ease-[var(--ease-out)] ${scoreBarColor}`}
                                  style={{ width: `${numericScore}%` }}
                                />
                              </div>
                              <div className="flex items-center gap-1.5 text-[11px] text-[#6b6b6b] tabular-nums leading-none">
                                <span>Skills {formatScoreValue(result.skills_score)}</span>
                                <span aria-hidden="true">·</span>
                                <span>Sem {formatScoreValue(result.semantic_score)}</span>
                              </div>
                            </div>
                          </td>

                          <td>
                            <div className="space-y-1">
                              <div className="flex flex-wrap items-center gap-1.5">
                                {matchedSkills.length === 0 ? (
                                  <span className="inline-flex items-center rounded-full bg-[#f7f7f5] border border-[#e6e6e1] px-2 py-0.5 text-[11px] font-medium text-[#7c7c79]">
                                    No skills matched
                                  </span>
                                ) : (
                                  <>
                                    {matchedSkills.slice(0, 2).map((skill) => (
                                      <span
                                        key={skill}
                                        title={skill}
                                        className="inline-flex items-center rounded-full bg-[#ecfdf5] border border-[#a7f3d0]/80 px-2 py-0.5 text-[11px] font-medium text-[#047857] max-w-[130px]"
                                      >
                                        <span className="truncate">{skill}</span>
                                      </span>
                                    ))}
                                    {matchedSkills.length > 2 && (
                                      <span className="inline-flex items-center rounded-full bg-[#f2f2ee] border border-[#e6e6e1] px-2 py-0.5 text-[11px] font-medium text-[#595959] tabular-nums">
                                        +{matchedSkills.length - 2}
                                      </span>
                                    )}
                                  </>
                                )}
                              </div>
                              {missingSkills.length > 0 ? (
                                <p className="text-[11px] text-[#7c7c79] tabular-nums">
                                  Missing {missingSkills.length} required{" "}
                                  {missingSkills.length === 1 ? "skill" : "skills"}
                                </p>
                              ) : matchedSkills.length > 0 ? (
                                <p className="text-[11px] font-medium text-[#047857]">
                                  All required skills matched
                                </p>
                              ) : null}
                            </div>
                          </td>

                          <td className="text-right whitespace-nowrap">
                            <div className="inline-flex items-center justify-end gap-1.5">
                              <button
                                type="button"
                                aria-expanded={isExpanded}
                                aria-controls={breakdownId}
                                onClick={() => handleToggleExpand(result.resume_id)}
                                className={`inline-flex items-center gap-1.5 h-8 rounded-full border px-3 text-xs font-medium transition-colors ${
                                  isExpanded
                                    ? "border-[#111111] bg-[#111111] text-white"
                                    : "border-[#e6e6e1] bg-[#f7f7f5] text-[#111111] hover:bg-[#111111] hover:border-[#111111] hover:text-white"
                                }`}
                              >
                                <LuChevronDown
                                  className={`h-3.5 w-3.5 transition-transform duration-150 ${
                                    isExpanded ? "rotate-180" : ""
                                  }`}
                                  aria-hidden="true"
                                />
                                Breakdown
                              </button>
                              {onInspectResume && (
                                <button
                                  type="button"
                                  onClick={() => onInspectResume(result.resume_id)}
                                  aria-label={`Inspect resume ${result.filename}`}
                                  title="Inspect resume"
                                  className="h-8 w-8 rounded-full border border-[#e6e6e1] bg-white text-[#595959] hover:text-[#111111] hover:bg-[#f2f2ee] inline-flex items-center justify-center transition-colors"
                                >
                                  <LuEye className="h-3.5 w-3.5" aria-hidden="true" />
                                </button>
                              )}
                            </div>
                          </td>
                        </tr>
                        {isExpanded && (
                          <tr id={breakdownId}>
                            <td colSpan={6} className="p-0">
                              <CandidateBreakdown
                                jobId={jobId}
                                result={result}
                                weights={run.weights}
                                decision={decision}
                                canEditDecisions={canEditDecisions}
                                onDecisionUpdated={onDecisionUpdated}
                              />
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {/* Mobile stacked cards view */}
            <ul className="md:hidden divide-y divide-line">
              {visibleResults.map((result) => {
                const isSelected = selectedIds.has(result.resume_id);
                const isExpanded = expandedIds.has(result.resume_id);
                const isReviewed = Boolean(reviewedByResumeId?.get(result.resume_id));
                const decision = decisionsByResumeId?.get(result.resume_id) ?? null;
                const displayName = result.candidate_name || result.filename;
                const breakdownId = `mobile-score-breakdown-${result.resume_id}`;
                const parseWarnings = Array.isArray(result.parse_warnings)
                  ? result.parse_warnings.filter((w) => typeof w === "string" && w.trim())
                  : [];

                return (
                  <li key={result.resume_id} className="p-4 space-y-3">
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex items-start gap-2.5 min-w-0 flex-1">
                        <label className="inline-flex items-center justify-center min-h-10 min-w-10 -ml-2 -mt-1 cursor-pointer shrink-0">
                          <input
                            type="checkbox"
                            checked={isSelected}
                            onChange={() => onToggleSelect?.(result.resume_id)}
                            aria-label={`Select ${displayName} for shortlist`}
                            className="h-4 w-4 rounded border-line-control accent-[#111111]"
                          />
                        </label>
                        <div className="min-w-0 space-y-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span
                              className={`inline-flex min-w-[30px] items-center justify-center rounded-full border px-2 py-0.5 text-[11px] tabular-nums ${getRankBadgeClass(result.rank)}`}
                            >
                              #{result.rank}
                            </span>
                            {isReviewed && (
                              <Badge variant="success" icon={LuCircleCheck}>
                                Reviewed
                              </Badge>
                            )}
                            {parseWarnings.length > 0 && (
                              <span title={parseWarnings.join(" • ")}>
                                <Badge variant="warning" icon={LuTriangleAlert}>
                                  {parseWarnings.length === 1 ? "1 warning" : `${parseWarnings.length} warnings`}
                                </Badge>
                              </span>
                            )}
                          </div>
                          <p className="text-sm font-semibold text-[#111111] break-words">
                            {result.candidate_name || "Name not extracted"}
                          </p>
                          <p className="text-xs text-ink-muted break-words">{result.filename}</p>
                          <div className="flex flex-wrap items-center gap-1.5 pt-1">
                            <CandidateStageControl
                              jobId={jobId}
                              resumeId={result.resume_id}
                              candidateLabel={displayName}
                              decision={decision}
                              canEdit={canEditDecisions}
                              onDecisionUpdated={onDecisionUpdated}
                            />
                            {decision?.notes && (
                              <Badge variant="neutral">Has notes</Badge>
                            )}
                          </div>
                        </div>
                      </div>

                      <div className="text-right shrink-0">
                        <p className="text-lg font-semibold font-display text-[#111111] tabular-nums">
                          {formatScoreValue(result.overall_score)}
                        </p>
                        <p className="text-[11px] text-ink-muted">out of 100</p>
                      </div>
                    </div>

                    <div className="flex flex-wrap gap-1.5 text-xs">
                      <Badge variant="neutral" className="tabular-nums">
                        Skills {formatScoreValue(result.skills_score)}
                      </Badge>
                      <Badge variant="neutral" className="tabular-nums">
                        Exp {formatScoreValue(result.experience_score)}
                      </Badge>
                      <Badge variant="neutral" className="tabular-nums">
                        Edu {formatScoreValue(result.education_score)}
                      </Badge>
                      <Badge variant="neutral" className="tabular-nums">
                        Sem {formatScoreValue(result.semantic_score)}
                      </Badge>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        aria-expanded={isExpanded}
                        aria-controls={breakdownId}
                        onClick={() => handleToggleExpand(result.resume_id)}
                        className={`inline-flex items-center gap-1.5 h-8 rounded-full border px-3 text-xs font-medium transition-colors ${
                          isExpanded
                            ? "border-[#111111] bg-[#111111] text-white"
                            : "border-[#e6e6e1] bg-[#f7f7f5] text-[#111111]"
                        }`}
                      >
                        <LuChevronDown
                          className={`h-3.5 w-3.5 transition-transform duration-150 ${
                            isExpanded ? "rotate-180" : ""
                          }`}
                          aria-hidden="true"
                        />
                        {isExpanded ? "Hide breakdown" : "Score breakdown"}
                      </button>
                      {onInspectResume && (
                        <button
                          type="button"
                          onClick={() => onInspectResume(result.resume_id)}
                          className="inline-flex items-center gap-1.5 h-8 rounded-full border border-[#e6e6e1] bg-white px-3 text-xs font-medium text-[#595959] hover:text-[#111111]"
                        >
                          <LuEye className="h-3.5 w-3.5" aria-hidden="true" />
                          Inspect resume
                        </button>
                      )}
                    </div>

                    {isExpanded && (
                      <div id={breakdownId} className="rounded-[12px] border border-[#e6e6e1] overflow-hidden">
                        <CandidateBreakdown
                          jobId={jobId}
                          result={result}
                          weights={run.weights}
                          decision={decision}
                          canEditDecisions={canEditDecisions}
                          onDecisionUpdated={onDecisionUpdated}
                        />
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </div>
    </div>
  );
}
