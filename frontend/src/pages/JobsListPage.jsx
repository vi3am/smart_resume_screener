import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import {
  FiArrowRight,
  FiBriefcase,
  FiPlus,
  FiRefreshCw,
  FiSearch,
  FiX,
} from "react-icons/fi";
import { extractApiError } from "../api/errorMessage.js";
import { listJobs } from "../api/jobsApi.js";
import GlobalNoticeBanner from "../components/feedback/GlobalNoticeBanner.jsx";
import Badge from "../components/ui/Badge.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import Input from "../components/ui/Input.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import Skeleton from "../components/ui/Skeleton.jsx";
import { consumeOneTimeLocationFlag } from "../context/authValidation.js";
import { useOrganization } from "../hooks/useOrganization.js";
import {
  computeJobMetrics,
  filterJobs,
  formatExperienceRequirement,
  formatJobDate,
  formatJobEducationLabel,
} from "../utils/jobDomain.js";
import { canWriteJobs, isReadOnlyOrg } from "../utils/rolePermissions.js";

const MAX_VISIBLE_SKILLS = 4;
const EMPTY_JOBS = [];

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
  const { activeOrganization, activeOrganizationId, isActiveOrgSuspended } = orgContext;
  const location = useLocation();
  const navigate = useNavigate();

  const [reloadToken, setReloadToken] = useState(0);
  const fetchKey = `${activeOrganizationId ?? "none"}:${reloadToken}`;
  const [jobsState, setJobsState] = useState({ key: null, items: [], error: "" });
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("active");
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
  const loadError = jobsState.key === fetchKey ? jobsState.error : "";

  const writable = canWriteJobs(orgContext);
  const readOnly = isReadOnlyOrg(orgContext);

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

    listJobs()
      .then((data) => {
        if (cancelled) return;
        setJobsState({ key: fetchKey, items: data, error: "" });
      })
      .catch((error) => {
        if (cancelled) return;
        const parsed = extractApiError(error, "Unable to load job postings right now.");
        setJobsState({ key: fetchKey, items: [], error: parsed.message });
      });

    return () => {
      cancelled = true;
    };
  }, [activeOrganizationId, fetchKey]);

  const metrics = useMemo(() => computeJobMetrics(jobs), [jobs]);
  const filteredJobs = useMemo(
    () => filterJobs(jobs, { query: searchQuery, status: statusFilter }),
    [jobs, searchQuery, statusFilter],
  );

  const filterOptions = [
    { value: "active", label: "Active", count: metrics.active },
    { value: "archived", label: "Archived", count: metrics.archived },
    { value: "all", label: "All", count: metrics.total },
  ];

  const hasActiveFilters = Boolean(searchQuery.trim()) || statusFilter !== "active";

  return (
    <div className="space-y-6">
      <PageHeader
        title="Job postings"
        description={
          activeOrganization
            ? `Create and manage role requirements for ${activeOrganization.name}.`
            : "Create and manage role requirements for your active organization."
        }
        action={
          writable ? (
            <Button as={Link} to="/jobs/new" variant="primary">
              <FiPlus className="h-4 w-4" aria-hidden="true" />
              Create job
            </Button>
          ) : null
        }
      />

      {deletedBanner && (
        <GlobalNoticeBanner
          variant="success"
          title="Job deleted"
          message={deletedBanner}
          onDismiss={() => setDeletedBanner("")}
        />
      )}

      {readOnly && !isActiveOrgSuspended && (
        <GlobalNoticeBanner
          variant="info"
          title="Read-only access"
          message="You can browse and inspect job postings in this organization, but creating, editing, archiving, or deleting jobs requires recruiter or administrator permissions."
        />
      )}

      {loadError && (
        <GlobalNoticeBanner
          variant="error"
          title="Unable to load job postings"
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
          className="p-4 sm:px-5 border-b border-line bg-surface flex flex-col md:flex-row md:items-center justify-between gap-3"
          aria-label="Filter job postings"
        >
          <div className="flex-1 min-w-0 max-w-md">
            <label htmlFor="jobs-search-input" className="sr-only">
              Search jobs by title
            </label>
            <Input
              id="jobs-search-input"
              type="search"
              value={searchQuery}
              onChange={(event) => setSearchQuery(event.target.value)}
              leadingIcon={FiSearch}
              placeholder="Search by job title..."
              trailingAction={
                searchQuery ? (
                  <button
                    type="button"
                    onClick={() => setSearchQuery("")}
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
                    onClick={() => setStatusFilter(option.value)}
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
            title="No job postings yet"
            description={
              writable
                ? "Add your first job posting to start structuring skills, experience, and education criteria."
                : "This organization does not have any job postings yet."
            }
            action={
              writable ? (
                <Button as={Link} to="/jobs/new" variant="primary">
                  <FiPlus className="h-4 w-4" aria-hidden="true" />
                  Create job
                </Button>
              ) : null
            }
            className="border-0 shadow-none rounded-none"
          />
        ) : !loadError && filteredJobs.length === 0 ? (
          <EmptyState
            icon={FiSearch}
            title="No matching job postings"
            description={
              searchQuery.trim()
                ? `No ${statusFilter === "all" ? "" : `${statusFilter} `}jobs matched "${searchQuery.trim()}".`
                : statusFilter === "active" && metrics.archived > 0
                  ? `There are no active jobs right now, but ${metrics.archived} archived job${metrics.archived === 1 ? "" : "s"} exist.`
                  : "No job postings match the selected filter."
            }
            action={
              <div className="flex flex-wrap items-center justify-center gap-2.5">
                {statusFilter === "active" && metrics.archived > 0 && !searchQuery.trim() ? (
                  <Button
                    type="button"
                    variant="secondary"
                    onClick={() => setStatusFilter("archived")}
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
                  {filteredJobs.map((job) => (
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
                          Open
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
              {filteredJobs.map((job) => (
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
                      Open details
                      <FiArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                    </Link>
                  </div>
                </li>
              ))}
            </ul>
          </>
        ) : null}
      </div>
    </div>
  );
}
