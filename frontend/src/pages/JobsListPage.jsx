import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import {
  FiArrowRight,
  FiBriefcase,
  FiChevronLeft,
  FiChevronRight,
  FiPlus,
  FiRefreshCw,
  FiSearch,
  FiX,
} from "react-icons/fi";
import { extractApiError } from "../api/errorMessage.js";
import { getJobQuota, listJobs } from "../api/jobsApi.js";
import GlobalNoticeBanner from "../components/feedback/GlobalNoticeBanner.jsx";
import Badge from "../components/ui/Badge.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import Input from "../components/ui/Input.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import RoleBadge from "../components/ui/RoleBadge.jsx";
import Skeleton from "../components/ui/Skeleton.jsx";
import { consumeOneTimeLocationFlag } from "../context/authValidation.js";
import { useOrganization } from "../hooks/useOrganization.js";
import {
  computeJobMetrics,
  deriveJobQuotaSummary,
  filterJobs,
  formatExperienceRequirement,
  formatJobDate,
  formatJobEducationLabel,
} from "../utils/jobDomain.js";
import { normalizeRoleKey } from "../utils/roleExperience.js";
import { canWriteJobs } from "../utils/rolePermissions.js";

const MAX_VISIBLE_SKILLS = 4;
const PAGE_SIZE = 8;
const EMPTY_JOBS = [];

function buildPageNumbers(currentPage, totalPages) {
  if (totalPages <= 5) {
    return Array.from({ length: totalPages }, (_, idx) => idx + 1);
  }
  const pages = [1];
  const start = Math.max(2, currentPage - 1);
  const end = Math.min(totalPages - 1, currentPage + 1);
  if (start > 2) pages.push("ellipsis-left");
  for (let p = start; p <= end; p += 1) pages.push(p);
  if (end < totalPages - 1) pages.push("ellipsis-right");
  pages.push(totalPages);
  return pages;
}

function SkillPreviewList({ skills }) {
  const list = Array.isArray(skills) ? skills : [];
  if (list.length === 0) {
    return <span className="text-xs text-ink-muted">No skills specified</span>;
  }

  const visible = list.slice(0, MAX_VISIBLE_SKILLS);
  const remaining = list.length - visible.length;

  return (
    <div className="flex flex-wrap gap-1.5">
      {visible.map((skill) => (
        <Badge key={skill} variant="neutral" className="max-w-[160px]">
          <span className="truncate">{skill}</span>
        </Badge>
      ))}
      {remaining > 0 && (
        <Badge variant="brand">+{remaining} more</Badge>
      )}
    </div>
  );
}

export default function JobsListPage() {
  const orgContext = useOrganization();
  const { activeOrganization, activeOrganizationId, activeRole } = orgContext;
  const location = useLocation();
  const navigate = useNavigate();

  const [reloadToken, setReloadToken] = useState(0);
  const fetchKey = `${activeOrganizationId ?? "none"}:${reloadToken}`;
  const [jobsState, setJobsState] = useState({
    key: null,
    items: [],
    quota: null,
    error: "",
  });
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("active");
  const [currentPage, setCurrentPage] = useState(1);
  const [deletedBanner, setDeletedBanner] = useState(() =>
    location.state?.jobDeletedTitle
      ? `Job posting "${location.state.jobDeletedTitle}" was permanently deleted.`
      : "",
  );

  const loading = jobsState.key !== fetchKey;
  const jobs = useMemo(
    () => (jobsState.key === fetchKey ? jobsState.items : EMPTY_JOBS),
    [jobsState, fetchKey],
  );
  const jobQuota = jobsState.key === fetchKey ? jobsState.quota : null;
  const loadError = jobsState.key === fetchKey ? jobsState.error : "";

  const normalizedRole = normalizeRoleKey(activeRole ?? activeOrganization?.role) ?? "viewer";
  const writable = canWriteJobs(orgContext);

  useEffect(() => {
    const { consumed, nextState } = consumeOneTimeLocationFlag(
      location.state,
      "jobDeletedTitle",
    );
    if (consumed) {
      navigate(`${location.pathname}${location.search}`, {
        replace: true,
        state: nextState,
      });
    }
  }, [location.pathname, location.search, location.state, navigate]);

  useEffect(() => {
    if (!activeOrganizationId) return undefined;
    let cancelled = false;

    Promise.allSettled([listJobs(), getJobQuota()]).then(([jobsOutcome, quotaOutcome]) => {
      if (cancelled) return;
      if (jobsOutcome.status === "fulfilled") {
        setJobsState({
          key: fetchKey,
          items: jobsOutcome.value,
          quota: quotaOutcome.status === "fulfilled" ? quotaOutcome.value : null,
          error: "",
        });
      } else {
        const parsed = extractApiError(
          jobsOutcome.reason,
          "Unable to load job postings right now.",
        );
        setJobsState({ key: fetchKey, items: [], quota: null, error: parsed.message });
      }
    });

    return () => {
      cancelled = true;
    };
  }, [activeOrganizationId, fetchKey]);

  const metrics = useMemo(() => computeJobMetrics(jobs), [jobs]);
  const quotaSummary = useMemo(
    () => deriveJobQuotaSummary(jobQuota, jobs, writable),
    [jobQuota, jobs, writable],
  );
  const filteredJobs = useMemo(
    () => filterJobs(jobs, { query: searchQuery, status: statusFilter }),
    [jobs, searchQuery, statusFilter],
  );

  const totalPages = Math.max(1, Math.ceil(filteredJobs.length / PAGE_SIZE));
  const safePage = Math.min(currentPage, totalPages);
  const pageStartIndex = (safePage - 1) * PAGE_SIZE;
  const paginatedJobs = filteredJobs.slice(pageStartIndex, pageStartIndex + PAGE_SIZE);
  const pageNumbers = useMemo(() => buildPageNumbers(safePage, totalPages), [safePage, totalPages]);

  const filterOptions = [
    { value: "active", label: "Active", count: metrics.active },
    { value: "archived", label: "Archived", count: metrics.archived },
    { value: "all", label: "All", count: metrics.total },
  ];

  const hasActiveFilters = Boolean(searchQuery.trim()) || statusFilter !== "active";

  const rowActionDesktop =
    normalizedRole === "viewer"
      ? "Review"
      : normalizedRole === "recruiter"
        ? "Screen"
        : "Manage";
  const rowActionMobile =
    normalizedRole === "viewer"
      ? "Review ranking"
      : normalizedRole === "recruiter"
        ? "Screen candidates"
        : "Manage job";

  function handleClearAllFilters() {
    setSearchQuery("");
    setStatusFilter("all");
    setCurrentPage(1);
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Job postings"
        badge={
          <div className="flex flex-wrap items-center gap-2">
            <RoleBadge role={normalizedRole} size="sm" />
            {!loading && !loadError && (
              <Badge
                variant={quotaSummary.isAtLimit ? "warning" : "neutral"}
                dot={quotaSummary.isAtLimit}
                className="tabular-nums"
              >
                {quotaSummary.usedCount} / {quotaSummary.maxJobs} jobs
              </Badge>
            )}
          </div>
        }
        action={
          writable ? (
            quotaSummary.canCreate || loading ? (
              <div className="kd-glow-wrap">
                <Button as={Link} to="/jobs/new" variant="primary">
                  <FiPlus className="h-4 w-4" aria-hidden="true" />
                  New job
                </Button>
              </div>
            ) : (
              <Button
                type="button"
                variant="secondary"
                disabled
                title={`Job description limit reached (${quotaSummary.usedCount}/${quotaSummary.maxJobs}). Delete an existing job to create a new one.`}
              >
                Job limit reached ({quotaSummary.usedCount}/{quotaSummary.maxJobs})
              </Button>
            )
          ) : null
        }
      />

      {!loading && !loadError && writable && quotaSummary.isAtLimit && (
        <GlobalNoticeBanner
          variant="info"
          title="Job description limit reached"
          message={`This organization is using ${quotaSummary.usedCount} of ${quotaSummary.maxJobs} job descriptions (active and archived combined). Delete an existing job to create a new one.`}
        />
      )}

      {deletedBanner && (
        <GlobalNoticeBanner
          variant="success"
          title="Job deleted"
          message={deletedBanner}
          onDismiss={() => setDeletedBanner("")}
        />
      )}

      {loadError && (
        <GlobalNoticeBanner
          variant="error"
          title="Couldn't load jobs"
          message={loadError}
          action={
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => setReloadToken((token) => token + 1)}
            >
              <FiRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Retry
            </Button>
          }
        />
      )}

      <div className="surface-card overflow-hidden">
        {/* Integrated Filter & Status Toolbar */}
        <section
          className="p-4 sm:px-5 border-b border-line bg-surface space-y-3"
          aria-label="Filter job postings"
        >
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
            <div className="flex-1 min-w-0 max-w-md">
              <label htmlFor="jobs-search-input" className="sr-only">
                Search jobs by title
              </label>
              <Input
                id="jobs-search-input"
                type="search"
                value={searchQuery}
                onChange={(event) => {
                  setSearchQuery(event.target.value);
                  setCurrentPage(1);
                }}
                leadingIcon={FiSearch}
                placeholder="Search by job title..."
                trailingAction={
                  searchQuery ? (
                    <button
                      type="button"
                      onClick={() => {
                        setSearchQuery("");
                        setCurrentPage(1);
                      }}
                      aria-label="Clear search query"
                      className="min-h-8.5 min-w-8.5 inline-flex items-center justify-center rounded-md text-ink-muted hover:text-ink hover:bg-surface-subtle transition-colors"
                    >
                      <FiX className="h-4 w-4" aria-hidden="true" />
                    </button>
                  ) : null
                }
              />
            </div>

            <div className="flex flex-wrap items-center justify-between md:justify-end gap-3">
              {!loading && !loadError && jobs.length > 0 && (
                <span
                  role="status"
                  aria-live="polite"
                  className="text-xs text-ink-muted tabular-nums"
                >
                  Showing <strong className="font-semibold text-ink">{filteredJobs.length}</strong> of{" "}
                  {jobs.length}
                </span>
              )}

              <div
                role="group"
                aria-label="Filter jobs by archive status"
                className="inline-flex flex-wrap items-center gap-1 rounded-[10px] bg-surface-subtle p-1 border border-line"
              >
                {filterOptions.map((option) => {
                  const selected = statusFilter === option.value;
                  return (
                    <button
                      key={option.value}
                      type="button"
                      aria-pressed={selected}
                      onClick={() => {
                        setStatusFilter(option.value);
                        setCurrentPage(1);
                      }}
                      className={`min-h-8 px-2.5 py-1 rounded-[6px] text-xs font-semibold transition-colors inline-flex items-center gap-1.5 ${
                        selected
                          ? "bg-surface text-ink shadow-[var(--shadow-xs)] border border-line"
                          : "text-ink-secondary hover:text-ink border border-transparent"
                      }`}
                    >
                      <span>{option.label}</span>
                      <span
                        className={`tabular-nums rounded-[4px] px-1.5 py-0.2 text-[11px] ${
                          selected
                            ? "bg-brand-soft text-brand"
                            : "bg-surface/80 text-ink-muted"
                        }`}
                      >
                        {option.count}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          {hasActiveFilters && (
            <div className="flex flex-wrap items-center gap-2 text-xs" aria-label="Active filters">
              {searchQuery.trim() && (
                <button
                  type="button"
                  onClick={() => {
                    setSearchQuery("");
                    setCurrentPage(1);
                  }}
                  className="inline-flex items-center gap-1.5 rounded-md border border-line bg-surface-subtle/60 px-2.5 py-1 text-xs font-medium text-ink-secondary hover:bg-surface-hover transition-colors"
                >
                  <span>Search: &ldquo;{searchQuery.trim()}&rdquo;</span>
                  <FiX className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
                </button>
              )}

              {statusFilter !== "active" && (
                <button
                  type="button"
                  onClick={() => {
                    setStatusFilter("active");
                    setCurrentPage(1);
                  }}
                  className="inline-flex items-center gap-1.5 rounded-md border border-line bg-surface-subtle/60 px-2.5 py-1 text-xs font-medium text-ink-secondary hover:bg-surface-hover transition-colors capitalize"
                >
                  <span>Status: {statusFilter}</span>
                  <FiX className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
                </button>
              )}

              <button
                type="button"
                onClick={handleClearAllFilters}
                className="text-xs font-semibold text-danger-text hover:underline px-1.5 py-1"
              >
                Clear filters
              </button>
            </div>
          )}
        </section>

        {loading ? (
          <div className="divide-y divide-line">
            {[0, 1, 2, 3].map((row) => (
              <div key={row} className="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="space-y-2 flex-1">
                  <Skeleton className="h-4 w-56" label={row === 0 ? "Loading job postings" : undefined} />
                  <Skeleton className="h-3.5 w-80 max-w-full" />
                </div>
                <Skeleton className="h-6 w-20" />
              </div>
            ))}
          </div>
        ) : !loadError && jobs.length === 0 ? (
          <EmptyState
            icon={FiBriefcase}
            rivePreset="empty-jobs"
            title="No jobs yet"
            description={
              writable
                ? "Add a role to start screening resumes."
                : "No job postings in this organization yet."
            }
            action={
              writable && quotaSummary.canCreate ? (
                <Button as={Link} to="/jobs/new" variant="primary">
                  <FiPlus className="h-4 w-4" aria-hidden="true" />
                  New job
                </Button>
              ) : null
            }
            className="border-0 shadow-none rounded-none"
          />
        ) : !loadError && filteredJobs.length === 0 ? (
          <EmptyState
            icon={FiSearch}
            rivePreset="empty-search"
            title="No matching jobs"
            description={
              searchQuery.trim()
                ? `No matches for "${searchQuery.trim()}".`
                : statusFilter === "active" && metrics.archived > 0
                  ? `${metrics.archived} archived ${metrics.archived === 1 ? "job" : "jobs"} available.`
                  : "Try adjusting the status filter."
            }
            action={
              <div className="flex flex-wrap items-center justify-center gap-2.5">
                {statusFilter === "active" && metrics.archived > 0 && !searchQuery.trim() ? (
                  <Button
                    type="button"
                    variant="secondary"
                    onClick={() => {
                      setStatusFilter("archived");
                      setCurrentPage(1);
                    }}
                  >
                    View archived jobs ({metrics.archived})
                  </Button>
                ) : null}
                {hasActiveFilters && (
                  <Button
                    type="button"
                    variant="secondary"
                    onClick={() => {
                      setSearchQuery("");
                      setStatusFilter("all");
                      setCurrentPage(1);
                    }}
                  >
                    Show all jobs
                  </Button>
                )}
              </div>
            }
            className="border-0 shadow-none rounded-none"
          />
        ) : !loadError ? (
          <>
            {/* Desktop table view */}
            <div className="hidden md:block overflow-x-auto">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col" className="w-[34%]">Job title</th>
                    <th scope="col" className="w-[20%]">Requirements</th>
                    <th scope="col" className="w-[26%]">Required skills</th>
                    <th scope="col" className="w-[12%] whitespace-nowrap">Created</th>
                    <th scope="col" className="w-[8%] text-right">Details</th>
                  </tr>
                </thead>
                <tbody>
                  {paginatedJobs.map((job) => (
                    <tr
                      key={job.id}
                      className="group hover:bg-surface-hover transition-colors align-middle"
                    >
                      <td>
                        <div className="flex flex-wrap items-center gap-2 min-w-0">
                          <Link
                            to={`/jobs/${job.id}`}
                            className="font-semibold text-ink hover:text-brand transition-colors break-words"
                          >
                            {job.title}
                          </Link>
                          {(statusFilter === "all" || job.is_archived) && (
                            <Badge variant={job.is_archived ? "neutral" : "success"} dot>
                              {job.is_archived ? "Archived" : "Active"}
                            </Badge>
                          )}
                        </div>
                      </td>
                      <td>
                        <p className="text-sm font-medium text-ink-secondary">
                          {formatExperienceRequirement(job.min_years_experience)}
                        </p>
                        <p className="text-xs text-ink-muted mt-0.5">
                          {formatJobEducationLabel(job.min_education_level)}
                        </p>
                      </td>
                      <td>
                        <SkillPreviewList skills={job.required_skills} />
                      </td>
                      <td className="whitespace-nowrap text-xs text-ink-muted tabular-nums">
                        {formatJobDate(job.created_at)}
                      </td>
                      <td className="text-right whitespace-nowrap">
                        <Link
                          to={`/jobs/${job.id}`}
                          className="inline-flex items-center gap-1 text-xs font-semibold text-brand hover:text-brand-hover py-1"
                          aria-label={`View details for ${job.title}`}
                        >
                          {rowActionDesktop}
                          <FiArrowRight className="h-3.5 w-3.5 group-hover:translate-x-0.5 transition-transform duration-150" aria-hidden="true" />
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Mobile stacked list view */}
            <ul className="md:hidden divide-y divide-line">
              {paginatedJobs.map((job) => (
                <li key={job.id} className="p-4 space-y-3">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0 flex-1 space-y-1">
                      <Link
                        to={`/jobs/${job.id}`}
                        className="text-sm font-semibold text-ink hover:text-brand break-words inline-block"
                      >
                        {job.title}
                      </Link>
                      <div className="flex flex-wrap items-center gap-2 text-xs text-ink-muted">
                        <span>{formatExperienceRequirement(job.min_years_experience)}</span>
                        <span className="text-line-strong" aria-hidden="true">|</span>
                        <span>{formatJobEducationLabel(job.min_education_level)}</span>
                      </div>
                    </div>
                    <Badge variant={job.is_archived ? "neutral" : "success"} dot className="shrink-0">
                      {job.is_archived ? "Archived" : "Active"}
                    </Badge>
                  </div>

                  <SkillPreviewList skills={job.required_skills} />

                  <div className="flex items-center justify-between pt-1 text-xs text-ink-muted">
                    <span className="tabular-nums">Created {formatJobDate(job.created_at)}</span>
                    <Link
                      to={`/jobs/${job.id}`}
                      className="inline-flex items-center gap-1 font-semibold text-brand hover:text-brand-hover min-h-9 px-2 -mr-2"
                    >
                      {rowActionMobile}
                      <FiArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                    </Link>
                  </div>
                </li>
              ))}
            </ul>

            {totalPages > 1 && (
              <nav
                aria-label="Jobs list pagination"
                className="px-5 py-3.5 border-t border-line flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs"
              >
                <span className="text-ink-muted tabular-nums">
                  Showing{" "}
                  <strong className="font-semibold text-ink">
                    {pageStartIndex + 1}–{Math.min(pageStartIndex + PAGE_SIZE, filteredJobs.length)}
                  </strong>{" "}
                  of {filteredJobs.length}
                </span>

                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    disabled={safePage <= 1}
                    onClick={() => setCurrentPage(Math.max(1, safePage - 1))}
                    className="inline-flex items-center gap-1 min-h-8 px-2.5 rounded-lg border border-line bg-surface text-xs font-medium text-ink-secondary hover:bg-surface-hover disabled:opacity-45 disabled:cursor-not-allowed transition-colors"
                  >
                    <FiChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                    Previous
                  </button>

                  {pageNumbers.map((entry) =>
                    typeof entry === "string" ? (
                      <span key={entry} className="px-1.5 text-ink-muted select-none">
                        …
                      </span>
                    ) : (
                      <button
                        key={entry}
                        type="button"
                        aria-current={entry === safePage ? "page" : undefined}
                        onClick={() => setCurrentPage(entry)}
                        className={`min-h-8 min-w-8 px-2 rounded-lg text-xs font-semibold tabular-nums transition-colors ${
                          entry === safePage
                            ? "bg-brand text-white"
                            : "border border-line bg-surface text-ink-secondary hover:bg-surface-hover"
                        }`}
                      >
                        {entry}
                      </button>
                    ),
                  )}

                  <button
                    type="button"
                    disabled={safePage >= totalPages}
                    onClick={() => setCurrentPage(Math.min(totalPages, safePage + 1))}
                    className="inline-flex items-center gap-1 min-h-8 px-2.5 rounded-lg border border-line bg-surface text-xs font-medium text-ink-secondary hover:bg-surface-hover disabled:opacity-45 disabled:cursor-not-allowed transition-colors"
                  >
                    Next
                    <FiChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                </div>
              </nav>
            )}
          </>
        ) : null}
      </div>
    </div>
  );
}
