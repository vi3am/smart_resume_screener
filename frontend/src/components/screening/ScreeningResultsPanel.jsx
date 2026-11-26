import { Fragment, useMemo, useState } from "react";
import { toast } from "sonner";
import {
  FiAlertTriangle,
  FiCheckCircle,
  FiChevronDown,
  FiChevronUp,
  FiDownload,
  FiEye,
  FiFilter,
  FiRotateCcw,
  FiSearch,
  FiX,
} from "react-icons/fi";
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
import { downloadShortlistCsv } from "../../utils/screeningCsv.js";
import {
  DEFAULT_SCREENING_FILTERS,
  SORT_OPTIONS,
  collectAvailableMatchedSkills,
  filterAndSortScoredResults,
  formatScoreValue,
  formatWeightPercent,
  getSelectedResults,
} from "../../utils/screeningDomain.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Badge from "../ui/Badge.jsx";
import Button from "../ui/Button.jsx";
import EmptyState from "../ui/EmptyState.jsx";
import Input from "../ui/Input.jsx";
import Select from "../ui/Select.jsx";

function ComponentScoreBar({ label, score, weight }) {
  const numeric = Number.isFinite(Number(score)) ? Math.min(100, Math.max(0, Number(score))) : 0;

  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between gap-2 text-xs">
        <span className="font-medium text-ink-secondary">
          {label}{" "}
          <span className="text-ink-muted font-normal">
            ({formatWeightPercent(weight)})
          </span>
        </span>
        <span className="font-semibold text-ink tabular-nums">
          {formatScoreValue(score)} / 100
        </span>
      </div>
      <div
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(numeric)}
        aria-label={`${label} score ${formatScoreValue(score)} out of 100`}
        className="h-2 w-full rounded-full bg-surface-subtle overflow-hidden"
      >
        <div
          className="h-full rounded-full bg-brand-accent transition-[width] duration-300 ease-[var(--ease-out)]"
          style={{ width: `${numeric}%` }}
        />
      </div>
    </div>
  );
}

function CandidateBreakdown({ result, weights }) {
  const matched = Array.isArray(result.matched_skills) ? result.matched_skills : [];
  const missing = Array.isArray(result.missing_skills) ? result.missing_skills : [];

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 p-4 sm:p-5 bg-surface-subtle/50 border-t border-line">
      <div className="space-y-3">
        <h4 className="text-xs font-semibold text-ink">Component score breakdown</h4>
        <div className="space-y-2.5">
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
      </div>

      <div className="space-y-4">
        <div className="space-y-2">
          <h4 className="text-xs font-semibold text-ink">Skill match evidence</h4>
          {matched.length === 0 && missing.length === 0 ? (
            <p className="text-xs text-ink-muted">
              This job posting has no required skills listed; skills score defaults to 100.0.
            </p>
          ) : (
            <div className="space-y-2.5">
              <div>
                <p className="text-[11px] font-semibold text-ink-muted mb-1">
                  Matched ({matched.length})
                </p>
                {matched.length === 0 ? (
                  <p className="text-xs text-ink-muted">None of the job&apos;s required skills were matched.</p>
                ) : (
                  <ul className="flex flex-wrap gap-1.5">
                    {matched.map((skill) => (
                      <li key={skill} className="max-w-full">
                        <Badge variant="success" className="max-w-full whitespace-normal break-words">
                          {skill}
                        </Badge>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div>
                <p className="text-[11px] font-semibold text-ink-muted mb-1">
                  Missing ({missing.length})
                </p>
                {missing.length === 0 ? (
                  <p className="text-xs text-success-text">All listed required skills were matched.</p>
                ) : (
                  <ul className="flex flex-wrap gap-1.5">
                    {missing.map((skill) => (
                      <li key={skill} className="max-w-full">
                        <Badge variant="warning" className="max-w-full whitespace-normal break-words">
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

        <dl className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1 text-xs">
          <div>
            <dt className="font-semibold text-ink-muted">Experience evidence</dt>
            <dd className="mt-0.5 text-ink">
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
            <dd className="mt-0.5 text-ink">
              Candidate: {formatResumeEducation(result.education_level, result.education_in_progress)}
            </dd>
            <dd className="text-ink-muted">
              Job requirement: {formatJobEducationLabel(result.required_education_level)}
            </dd>
          </div>
        </dl>
      </div>
    </div>
  );
}

export default function ScreeningResultsPanel({
  jobId,
  jobTitle,
  run,
  isStale = false,
  reviewedByResumeId,
  selectedIds,
  onToggleSelect,
  onSelectMany,
  onClearSelection,
  onInspectResume,
}) {
  const [filters, setFilters] = useState(DEFAULT_SCREENING_FILTERS);
  const [expandedIds, setExpandedIds] = useState(() => new Set());
  const [exportNotice, setExportNotice] = useState("");
  const [exportError, setExportError] = useState("");

  const results = useMemo(
    () => (Array.isArray(run?.results) ? run.results : []),
    [run],
  );

  const availableMatchedSkills = useMemo(
    () => collectAvailableMatchedSkills(results),
    [results],
  );

  const visibleResults = useMemo(
    () => filterAndSortScoredResults(results, filters, { reviewedByResumeId }),
    [results, filters, reviewedByResumeId],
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
    setExportNotice("");

    if (selectedResults.length === 0) {
      setExportError("Select at least one candidate row before exporting a shortlist CSV.");
      return;
    }

    const exported = downloadShortlistCsv(selectedResults, { jobId, jobTitle });
    if (exported) {
      toast.success(
        `Exported ${selectedResults.length} shortlisted ${selectedResults.length === 1 ? "candidate" : "candidates"} to CSV.`
      );
    }
  }

  const allVisibleSelected =
    visibleResults.length > 0
    && visibleResults.every((row) => selectedIds.has(row.resume_id));

  return (
    <div className="space-y-4">
      {/* Run Metadata & Shortlist Toolbar */}
      <div className="surface-card overflow-hidden">
        <div className="px-5 py-4 border-b border-line flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div className="space-y-1 min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-semibold text-ink">Ranked candidate evaluation</h3>
              {isStale && (
                <Badge variant="warning" icon={FiAlertTriangle}>
                  Outdated
                </Badge>
              )}
            </div>
            <p className="text-xs text-ink-muted tabular-nums">
              <span className="font-mono text-ink-secondary">Run #{run.id}</span> ·{" "}
              <span className="font-mono text-ink-secondary">{run.method}</span> · Generated{" "}
              {formatJobDate(run.created_at)} · {results.length} scored{" "}
              {results.length === 1 ? "resume" : "resumes"}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <Button
              type="button"
              variant={selectedResults.length > 0 ? "primary" : "secondary"}
              size="sm"
              onClick={handleExportCsv}
            >
              <FiDownload className="h-3.5 w-3.5" aria-hidden="true" />
              Export shortlist CSV ({selectedResults.length})
            </Button>
          </div>
        </div>

        {/* Session Shortlist Info Bar */}
        <div
          className={`px-5 py-2.5 border-b border-line flex flex-wrap items-center justify-between gap-2 text-xs transition-colors ${
            selectedResults.length > 0
              ? "bg-brand-soft/75 border-brand-border/60"
              : "bg-surface-subtle/50"
          }`}
        >
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-ink tabular-nums">
              Session shortlist: {selectedResults.length} selected
            </span>
            <span className="text-ink-muted">
              {selectedResults.length > 0
                ? "Ready for CSV export."
                : "Select candidate rows below to export a shortlist CSV."}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {visibleResults.length > 0 && (
              <button
                type="button"
                onClick={() =>
                  onSelectMany?.(
                    visibleResults.map((row) => row.resume_id),
                    !allVisibleSelected,
                  )
                }
                className="font-semibold text-brand hover:text-brand-hover min-h-8 px-1.5"
              >
                {allVisibleSelected ? "Unselect visible" : "Select visible"}
              </button>
            )}
            {selectedResults.length > 0 && (
              <button
                type="button"
                onClick={() => onClearSelection?.()}
                className="font-semibold text-ink-secondary hover:text-ink min-h-8 px-1.5"
              >
                Clear shortlist
              </button>
            )}
          </div>
        </div>

        {(exportNotice || exportError) && (
          <div className="px-5 pt-4">
            {exportNotice && (
              <GlobalNoticeBanner
                variant="success"
                message={exportNotice}
                onDismiss={() => setExportNotice("")}
              />
            )}
            {exportError && (
              <GlobalNoticeBanner
                variant="warning"
                message={exportError}
                onDismiss={() => setExportError("")}
              />
            )}
          </div>
        )}

        {/* Filter & Sort Controls */}
        <div className="p-4 sm:px-5 border-b border-line space-y-3" aria-label="Filter and sort scored candidates">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3">
            <div className="sm:col-span-2">
              <label htmlFor="screening-search" className="block text-[11px] font-semibold text-ink-muted mb-1">
                Search candidate or skill
              </label>
              <Input
                id="screening-search"
                type="search"
                value={filters.query}
                onChange={(event) => updateFilter("query", event.target.value)}
                leadingIcon={FiSearch}
                placeholder="Name, filename, or skill..."
                trailingAction={
                  filters.query ? (
                    <button
                      type="button"
                      onClick={() => updateFilter("query", "")}
                      aria-label="Clear candidate search"
                      className="min-h-9 min-w-9 inline-flex items-center justify-center rounded-md text-ink-muted hover:text-ink"
                    >
                      <FiX className="h-4 w-4" aria-hidden="true" />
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
              >
                <option value="all">All resumes</option>
                <option value="reviewed">Reviewed only</option>
                <option value="unreviewed">Unreviewed only</option>
              </Select>
            </div>
          </div>

          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1">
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
                  className="min-w-[205px]"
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
                >
                  <FiRotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                  Reset filters
                </Button>
              )}
            </div>
          </div>

          {hasActiveFilters && (
            <div className="flex flex-wrap items-center gap-2 pt-1 text-xs" aria-label="Active screening filters">
              {filters.query.trim() && (
                <button
                  type="button"
                  onClick={() => updateFilter("query", "")}
                  className="inline-flex items-center gap-1.5 rounded-md border border-line bg-surface-subtle/60 px-2.5 py-1 text-xs font-medium text-ink-secondary hover:bg-surface-hover transition-colors"
                >
                  <span>Query: &ldquo;{filters.query.trim()}&rdquo;</span>
                  <FiX className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
                </button>
              )}

              {Boolean(String(filters.minScore).trim()) && (
                <button
                  type="button"
                  onClick={() => updateFilter("minScore", "")}
                  className="inline-flex items-center gap-1.5 rounded-md border border-line bg-surface-subtle/60 px-2.5 py-1 text-xs font-medium text-ink-secondary hover:bg-surface-hover transition-colors tabular-nums"
                >
                  <span>Min score: ≥{String(filters.minScore).trim()}</span>
                  <FiX className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
                </button>
              )}

              {filters.educationLevel !== "all" && (
                <button
                  type="button"
                  onClick={() => updateFilter("educationLevel", "all")}
                  className="inline-flex items-center gap-1.5 rounded-md border border-line bg-surface-subtle/60 px-2.5 py-1 text-xs font-medium text-ink-secondary hover:bg-surface-hover transition-colors"
                >
                  <span>
                    Education:{" "}
                    {filters.educationLevel === "not_extracted"
                      ? "Not extracted"
                      : formatJobEducationLabel(filters.educationLevel)}
                  </span>
                  <FiX className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
                </button>
              )}

              {Boolean(filters.matchedSkill) && (
                <button
                  type="button"
                  onClick={() => updateFilter("matchedSkill", "")}
                  className="inline-flex items-center gap-1.5 rounded-md border border-line bg-surface-subtle/60 px-2.5 py-1 text-xs font-medium text-ink-secondary hover:bg-surface-hover transition-colors"
                >
                  <span>Matched skill: {filters.matchedSkill}</span>
                  <FiX className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
                </button>
              )}

              {filters.skillsReview !== "all" && (
                <button
                  type="button"
                  onClick={() => updateFilter("skillsReview", "all")}
                  className="inline-flex items-center gap-1.5 rounded-md border border-line bg-surface-subtle/60 px-2.5 py-1 text-xs font-medium text-ink-secondary hover:bg-surface-hover transition-colors"
                >
                  <span>
                    Skills review:{" "}
                    {filters.skillsReview === "reviewed" ? "Reviewed only" : "Unreviewed only"}
                  </span>
                  <FiX className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
                </button>
              )}

              {filters.sortBy !== "rank" && (
                <button
                  type="button"
                  onClick={() => updateFilter("sortBy", "rank")}
                  className="inline-flex items-center gap-1.5 rounded-md border border-line bg-surface-subtle/60 px-2.5 py-1 text-xs font-medium text-ink-secondary hover:bg-surface-hover transition-colors"
                >
                  <span>
                    Sort:{" "}
                    {SORT_OPTIONS.find((opt) => opt.value === filters.sortBy)?.label ?? filters.sortBy}
                  </span>
                  <FiX className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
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
            icon={FiFilter}
            title="No scored candidates in this run"
            description="The scoring run returned zero candidate rows."
            className="border-0 shadow-none rounded-none"
          />
        ) : visibleResults.length === 0 ? (
          <EmptyState
            icon={FiSearch}
            title="No candidates match your filters"
            description="Adjust or reset your search, score threshold, or skill filters to view all scored candidates."
            action={
              <Button type="button" variant="secondary" size="sm" onClick={handleResetFilters}>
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
                    <th scope="col" className="w-[5%]">
                      <span className="sr-only">Shortlist selection</span>
                    </th>
                    <th scope="col" className="w-[8%] whitespace-nowrap">Rank</th>
                    <th scope="col" className="w-[28%]">Candidate / resume</th>
                    <th scope="col" className="w-[14%] whitespace-nowrap">Overall score</th>
                    <th scope="col" className="w-[29%]">Matched / missing skills</th>
                    <th scope="col" className="w-[16%] text-right">Details</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleResults.map((result) => {
                    const isSelected = selectedIds.has(result.resume_id);
                    const isExpanded = expandedIds.has(result.resume_id);
                    const isReviewed = Boolean(reviewedByResumeId?.get(result.resume_id));
                    const displayName = result.candidate_name || result.filename;
                    const breakdownId = `score-breakdown-${result.resume_id}`;

                    const numericScore = Number.isFinite(Number(result.overall_score))
                      ? Math.min(100, Math.max(0, Number(result.overall_score)))
                      : 0;
                    const scoreBarColor =
                      numericScore >= 70
                        ? "bg-brand"
                        : numericScore >= 45
                          ? "bg-brand-periwinkle"
                          : "bg-amber-600/80";

                    return (
                      <Fragment key={result.resume_id}>
                        <tr
                          className={`transition-colors align-top ${
                            isSelected
                              ? "bg-brand-soft/35 hover:bg-brand-soft/55"
                              : "hover:bg-surface-hover"
                          }`}
                        >
                          <td>
                            <label className="inline-flex items-center justify-center min-h-9 min-w-9 cursor-pointer">
                              <input
                                type="checkbox"
                                checked={isSelected}
                                onChange={() => onToggleSelect?.(result.resume_id)}
                                aria-label={`Select ${displayName} for shortlist`}
                                className="h-4 w-4 rounded border-line-control accent-brand"
                              />
                            </label>
                          </td>
                          <td>
                            <Badge
                              variant={result.rank === 1 ? "brand" : "neutral"}
                              className="tabular-nums font-semibold"
                            >
                              #{result.rank}
                            </Badge>
                          </td>
                          <td>
                            <div className="min-w-0 space-y-1">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <p className="font-semibold text-ink break-words">
                                  {result.candidate_name || (
                                    <span className="text-ink-secondary font-medium">
                                      Name not extracted
                                    </span>
                                  )}
                                </p>
                                {isReviewed && (
                                  <Badge variant="success" icon={FiCheckCircle}>
                                    Reviewed
                                  </Badge>
                                )}
                              </div>
                              <p className="text-xs text-ink-muted break-words">
                                {result.filename}
                              </p>
                            </div>
                          </td>
                          <td>
                            <div className="space-y-1.5 min-w-[148px]">
                              <div className="flex items-center gap-2.5">
                                <div
                                  className="h-2 w-24 rounded-full bg-surface-subtle overflow-hidden shrink-0"
                                  aria-hidden="true"
                                >
                                  <div
                                    className={`h-full rounded-full transition-[width] duration-300 ease-[var(--ease-out)] ${scoreBarColor}`}
                                    style={{ width: `${numericScore}%` }}
                                  />
                                </div>
                                <p
                                  className="text-sm font-bold font-display text-ink tabular-nums"
                                  aria-label={`Overall score ${formatScoreValue(result.overall_score)} out of 100`}
                                >
                                  {formatScoreValue(result.overall_score)}
                                </p>
                              </div>
                              <div className="flex flex-wrap gap-x-2 gap-y-0.5 text-[11px] text-ink-muted tabular-nums">
                                <span>Skills {formatScoreValue(result.skills_score)}</span>
                                <span>·</span>
                                <span>Sem {formatScoreValue(result.semantic_score)}</span>
                              </div>
                            </div>
                          </td>
                          <td>
                            <div className="space-y-1.5">
                              <div className="flex flex-wrap gap-1">
                                {(result.matched_skills || []).slice(0, 3).map((skill) => (
                                  <Badge key={skill} variant="success" className="max-w-[140px]">
                                    <span className="truncate">{skill}</span>
                                  </Badge>
                                ))}
                                {(result.matched_skills || []).length > 3 && (
                                  <Badge variant="neutral">
                                    +{result.matched_skills.length - 3} matched
                                  </Badge>
                                )}
                              </div>
                              {(result.missing_skills || []).length > 0 && (
                                <p className="text-xs text-ink-muted tabular-nums">
                                  Missing {result.missing_skills.length} required{" "}
                                  {result.missing_skills.length === 1 ? "skill" : "skills"}
                                </p>
                              )}
                            </div>
                          </td>
                          <td className="text-right whitespace-nowrap">
                            <div className="inline-flex items-center justify-end gap-1">
                              <Button
                                type="button"
                                variant="secondary"
                                size="sm"
                                aria-expanded={isExpanded}
                                aria-controls={breakdownId}
                                onClick={() => handleToggleExpand(result.resume_id)}
                              >
                                {isExpanded ? (
                                  <FiChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
                                ) : (
                                  <FiChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                                )}
                                Breakdown
                              </Button>
                              {onInspectResume && (
                                <Button
                                  type="button"
                                  variant="ghost"
                                  size="sm"
                                  onClick={() => onInspectResume(result.resume_id)}
                                  aria-label={`Inspect resume ${result.filename}`}
                                >
                                  <FiEye className="h-3.5 w-3.5" aria-hidden="true" />
                                </Button>
                              )}
                            </div>
                          </td>
                        </tr>
                        {isExpanded && (
                          <tr id={breakdownId}>
                            <td colSpan={6} className="p-0">
                              <CandidateBreakdown result={result} weights={run.weights} />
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
                const displayName = result.candidate_name || result.filename;
                const breakdownId = `mobile-score-breakdown-${result.resume_id}`;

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
                            className="h-4 w-4 rounded border-line-control accent-brand"
                          />
                        </label>
                        <div className="min-w-0 space-y-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge variant={result.rank === 1 ? "brand" : "neutral"} className="tabular-nums">
                              #{result.rank}
                            </Badge>
                            {isReviewed && (
                              <Badge variant="success" icon={FiCheckCircle}>
                                Reviewed
                              </Badge>
                            )}
                          </div>
                          <p className="text-sm font-semibold text-ink break-words">
                            {result.candidate_name || "Name not extracted"}
                          </p>
                          <p className="text-xs text-ink-muted break-words">{result.filename}</p>
                        </div>
                      </div>

                      <div className="text-right shrink-0">
                        <p className="text-lg font-bold font-display text-ink tabular-nums">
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
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        aria-expanded={isExpanded}
                        aria-controls={breakdownId}
                        onClick={() => handleToggleExpand(result.resume_id)}
                      >
                        {isExpanded ? (
                          <FiChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
                        ) : (
                          <FiChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                        )}
                        {isExpanded ? "Hide breakdown" : "Score breakdown"}
                      </Button>
                      {onInspectResume && (
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          onClick={() => onInspectResume(result.resume_id)}
                        >
                          <FiEye className="h-3.5 w-3.5" aria-hidden="true" />
                          Inspect resume
                        </Button>
                      )}
                    </div>

                    {isExpanded && (
                      <div id={breakdownId} className="rounded-lg border border-line overflow-hidden">
                        <CandidateBreakdown result={result} weights={run.weights} />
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
