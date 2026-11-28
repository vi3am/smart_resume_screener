import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  FiArchive,
  FiArrowRight,
  FiArrowUpRight,
  FiBriefcase,
  FiCheckCircle,
  FiChevronLeft,
  FiChevronRight,
  FiLayers,
  FiPlus,
  FiRefreshCw,
  FiSearch,
  FiSliders,
  FiUsers,
  FiX,
} from "react-icons/fi";
import { extractApiError } from "../api/errorMessage.js";
import { listJobs } from "../api/jobsApi.js";
import {
  listOrganizationInvitations,
  listOrganizationMembers,
} from "../api/organizationsApi.js";
import RoleDashboardHeader from "../components/dashboard/RoleDashboardHeader.jsx";
import RoleDashboardWorkbench from "../components/dashboard/RoleDashboardWorkbench.jsx";
import GlobalNoticeBanner from "../components/feedback/GlobalNoticeBanner.jsx";
import Badge from "../components/ui/Badge.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import Input from "../components/ui/Input.jsx";
import Select from "../components/ui/Select.jsx";
import Skeleton from "../components/ui/Skeleton.jsx";
import { useOrganization } from "../hooks/useOrganization.js";
import {
  EDUCATION_LEVEL_OPTIONS,
  computeJobMetrics,
  formatExperienceRequirement,
  formatJobDate,
  formatJobEducationLabel,
} from "../utils/jobDomain.js";
import { canManageMembers } from "../utils/organizationDomain.js";
import { normalizeRoleKey } from "../utils/roleExperience.js";
import { canWriteJobs } from "../utils/rolePermissions.js";

const PAGE_SIZE = 6;
const EMPTY_JOBS = [];
const EMPTY_MEMBERS = [];
const EMPTY_INVITATIONS = [];

const JOB_SORT_OPTIONS = [
  { value: "newest", label: "Latest" },
  { value: "skills_desc", label: "Most skills" },
  { value: "title_asc", label: "Title (A–Z)" },
];

function KpiStatCard({ label, value, pillText, icon, accent = false }) {
  const Icon = icon;
  return (
    <div className="surface-card rounded-[24px] p-5 flex flex-col items-center text-center justify-between gap-2.5">
      <span
        className={`h-11 w-11 rounded-full flex items-center justify-center shrink-0 ${
          accent
            ? "bg-[#111111] text-white shadow-[0_6px_14px_-6px_rgba(17,17,17,0.45)]"
            : "bg-[#f4f5f6] text-[#111111]"
        }`}
        aria-hidden="true"
      >
        <Icon className="h-4.5 w-4.5" />
      </span>

      <p className="text-[26px] font-semibold font-display text-ink tabular-nums tracking-[-0.03em] leading-none pt-1">
        {value}
      </p>

      <p className="text-xs font-medium text-ink-muted leading-tight">{label}</p>

      <span
        className={`inline-flex items-center gap-0.5 rounded-full border px-2 py-0.5 text-[11px] font-medium tabular-nums ${
          accent
            ? "border-[#a7f3d0] bg-[#ecfdf5] text-[#065f46]"
            : "border-line bg-surface-subtle text-ink-secondary"
        }`}
      >
        <FiArrowUpRight className="h-3 w-3" aria-hidden="true" />
        {pillText}
      </span>
    </div>
  );
}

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

export default function WorkspaceOverviewPage() {
  const orgContext = useOrganization();
  const {
    activeOrganization,
    activeOrganizationId,
    activeRole,
    isActiveOrgSuspended,
  } = orgContext;

  const [reloadToken, setReloadToken] = useState(0);
  const fetchKey = `${activeOrganizationId ?? "none"}:${reloadToken}`;
  const [jobsState, setJobsState] = useState({ key: null, items: [], error: "" });

  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [educationFilter, setEducationFilter] = useState("all");
  const [sortBy, setSortBy] = useState("newest");
  const [currentPage, setCurrentPage] = useState(1);

  const loading = jobsState.key !== fetchKey;
  const jobs = useMemo(
    () => (jobsState.key === fetchKey ? jobsState.items : EMPTY_JOBS),
    [jobsState, fetchKey],
  );
  const loadError = jobsState.key === fetchKey ? jobsState.error : "";

  const normalizedRole = normalizeRoleKey(activeRole ?? activeOrganization?.role) ?? "viewer";
  const writable = canWriteJobs(orgContext);
  const manageableTeam = canManageMembers(orgContext);

  const teamKey = `${activeOrganizationId ?? "none"}:${reloadToken}:${manageableTeam}`;
  const [teamState, setTeamState] = useState({
    key: null,
    members: EMPTY_MEMBERS,
    invitations: EMPTY_INVITATIONS,
    membersCount: null,
    pendingInvitesCount: null,
  });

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
        const parsed = extractApiError(
          error,
          "Unable to load workspace job metrics right now.",
        );
        setJobsState({ key: fetchKey, items: [], error: parsed.message });
      });

    return () => {
      cancelled = true;
    };
  }, [activeOrganizationId, fetchKey]);

  useEffect(() => {
    if (!activeOrganizationId || !manageableTeam) return undefined;
    let cancelled = false;

    Promise.allSettled([
      listOrganizationMembers(activeOrganizationId),
      listOrganizationInvitations(activeOrganizationId),
    ]).then(([membersOutcome, invitationsOutcome]) => {
      if (cancelled) return;
      const safeMembers =
        membersOutcome.status === "fulfilled" && Array.isArray(membersOutcome.value)
          ? membersOutcome.value
          : EMPTY_MEMBERS;
      const safeInvitations =
        invitationsOutcome.status === "fulfilled" && Array.isArray(invitationsOutcome.value)
          ? invitationsOutcome.value
          : EMPTY_INVITATIONS;
      const pendingInvitesCount =
        invitationsOutcome.status === "fulfilled"
          ? safeInvitations.filter(
              (inv) =>
                typeof inv?.status !== "string"
                || inv.status.trim().toLowerCase() === "pending",
            ).length
          : null;
      setTeamState({
        key: teamKey,
        members: safeMembers,
        invitations: safeInvitations,
        membersCount: membersOutcome.status === "fulfilled" ? safeMembers.length : null,
        pendingInvitesCount,
      });
    });

    return () => {
      cancelled = true;
    };
  }, [activeOrganizationId, manageableTeam, teamKey]);

  const teamReady = teamState.key === teamKey;
  const teamMembers = teamReady ? teamState.members : EMPTY_MEMBERS;
  const teamInvitations = teamReady ? teamState.invitations : EMPTY_INVITATIONS;
  const teamMembersCount = teamReady ? teamState.membersCount : null;
  const pendingInvitesCount = teamReady ? teamState.pendingInvitesCount : null;

  const metrics = useMemo(() => computeJobMetrics(jobs), [jobs]);
  const uniqueRequiredSkillsCount = useMemo(() => {
    const skillSet = new Set();
    for (const job of jobs) {
      if (!job.is_archived && Array.isArray(job.required_skills)) {
        for (const skill of job.required_skills) {
          if (typeof skill === "string" && skill.trim()) {
            skillSet.add(skill.trim().toLowerCase());
          }
        }
      }
    }
    return skillSet.size;
  }, [jobs]);

  const maxSkillsCount = useMemo(() => {
    let max = 1;
    for (const job of jobs) {
      const len = Array.isArray(job.required_skills) ? job.required_skills.length : 0;
      if (len > max) max = len;
    }
    return max;
  }, [jobs]);

  const filteredAndSortedJobs = useMemo(() => {
    const normalizedQuery = searchQuery.trim().toLowerCase();
    const list = jobs.filter((job) => {
      if (!job || typeof job !== "object") return false;
      const isArchived = Boolean(job.is_archived);
      if (statusFilter === "active" && isArchived) return false;
      if (statusFilter === "archived" && !isArchived) return false;
      if (educationFilter !== "all" && job.min_education_level !== educationFilter) {
        return false;
      }
      if (normalizedQuery) {
        const title = typeof job.title === "string" ? job.title.toLowerCase() : "";
        const skills = Array.isArray(job.required_skills) ? job.required_skills : [];
        const matchesSkill = skills.some(
          (skill) => typeof skill === "string" && skill.toLowerCase().includes(normalizedQuery),
        );
        if (!title.includes(normalizedQuery) && !matchesSkill) return false;
      }
      return true;
    });

    return [...list].sort((a, b) => {
      if (sortBy === "skills_desc") {
        const diff =
          (Array.isArray(b.required_skills) ? b.required_skills.length : 0)
          - (Array.isArray(a.required_skills) ? a.required_skills.length : 0);
        if (diff !== 0) return diff;
      }
      if (sortBy === "title_asc") {
        return String(a.title || "").localeCompare(String(b.title || ""));
      }
      const timeA = a.created_at ? new Date(a.created_at).getTime() : 0;
      const timeB = b.created_at ? new Date(b.created_at).getTime() : 0;
      if (timeB !== timeA) return timeB - timeA;
      return (Number(b.id) || 0) - (Number(a.id) || 0);
    });
  }, [jobs, searchQuery, statusFilter, educationFilter, sortBy]);

  const totalPages = Math.max(1, Math.ceil(filteredAndSortedJobs.length / PAGE_SIZE));
  const safePage = Math.min(currentPage, totalPages);
  const pageStartIndex = (safePage - 1) * PAGE_SIZE;
  const paginatedJobs = filteredAndSortedJobs.slice(pageStartIndex, pageStartIndex + PAGE_SIZE);
  const pageNumbers = useMemo(() => buildPageNumbers(safePage, totalPages), [safePage, totalPages]);

  const hasActiveFilters =
    Boolean(searchQuery.trim()) || statusFilter !== "all" || educationFilter !== "all";

  function handleSearchChange(event) {
    setSearchQuery(event.target.value);
    setCurrentPage(1);
  }

  function handleStatusChange(event) {
    setStatusFilter(event.target.value);
    setCurrentPage(1);
  }

  function handleEducationChange(event) {
    setEducationFilter(event.target.value);
    setCurrentPage(1);
  }

  function handleSortChange(event) {
    setSortBy(event.target.value);
    setCurrentPage(1);
  }

  function handleClearFilters() {
    setSearchQuery("");
    setStatusFilter("all");
    setEducationFilter("all");
    setCurrentPage(1);
  }

  const activePct =
    metrics.total > 0 ? Math.round((metrics.active / metrics.total) * 100) : 0;
  const archivedPct =
    metrics.total > 0 ? Math.round((metrics.archived / metrics.total) * 100) : 0;

  const rowActionDesktop =
    normalizedRole === "viewer"
      ? "Review ranking"
      : normalizedRole === "recruiter"
        ? "Screen"
        : "Manage";
  const rowActionMobile =
    normalizedRole === "viewer"
      ? "Review ranking"
      : normalizedRole === "recruiter"
        ? "Screen candidates"
        : "Manage job";

  return (
    <div className="space-y-6">
      <RoleDashboardHeader
        role={normalizedRole}
        activeOrganization={activeOrganization}
        writable={writable}
        isSuspended={isActiveOrgSuspended}
      />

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

      {/* Row 1: Jobgio Quick Stats Vertical Bento Row */}
      <section aria-label="Job summary metrics">
        {loading ? (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
            <div className="lg:col-span-3 surface-card rounded-[24px] p-5 flex flex-col justify-center gap-2">
              <Skeleton className="h-4 w-24" label="Loading job metrics" />
              <Skeleton className="h-3.5 w-32" />
            </div>
            <div className="lg:col-span-9 grid grid-cols-2 sm:grid-cols-4 gap-3.5">
              {[0, 1, 2, 3].map((index) => (
                <div
                  key={index}
                  className="surface-card rounded-[24px] p-5 flex flex-col items-center justify-between gap-3 min-h-[146px]"
                >
                  <Skeleton className="h-11 w-11 rounded-full" />
                  <Skeleton className="h-7 w-12" />
                  <Skeleton className="h-3.5 w-20" />
                </div>
              ))}
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
            <div className="lg:col-span-3 flex flex-col justify-center px-1 py-2">
              <div className="inline-flex items-center gap-2 text-[11px] font-medium text-ink-muted uppercase tracking-wider">
                <span className="h-1.5 w-1.5 rounded-full bg-[#059669]" aria-hidden="true" />
                Overview
              </div>
              <h2 className="text-lg font-semibold text-ink tracking-[-0.02em] mt-1">
                Quick Stats
              </h2>
              <p className="text-xs text-ink-muted mt-1 tabular-nums">
                {metrics.active} active · {metrics.total} total
              </p>
            </div>

            <div className="lg:col-span-9 grid grid-cols-2 sm:grid-cols-4 gap-3.5">
              <KpiStatCard
                label="Total jobs"
                value={metrics.total}
                pillText={`${metrics.active} active`}
                icon={FiLayers}
              />
              <KpiStatCard
                label="Active pipeline"
                value={metrics.active}
                pillText={`${activePct}%`}
                icon={FiCheckCircle}
                accent
              />
              {manageableTeam ? (
                <KpiStatCard
                  label="Team members"
                  value={teamReady && teamMembersCount !== null ? teamMembersCount : "—"}
                  pillText={
                    teamReady && pendingInvitesCount !== null && pendingInvitesCount > 0
                      ? `${pendingInvitesCount} pending`
                      : `${metrics.archived} archived`
                  }
                  icon={FiUsers}
                />
              ) : (
                <KpiStatCard
                  label="Archived jobs"
                  value={metrics.archived}
                  pillText={`${archivedPct}%`}
                  icon={FiArchive}
                />
              )}
              <KpiStatCard
                label="Tracked skills"
                value={uniqueRequiredSkillsCount}
                pillText="40% weight"
                icon={FiSliders}
              />
            </div>
          </div>
        )}
      </section>

      {!loading && !loadError && (
        <RoleDashboardWorkbench
          role={normalizedRole}
          jobs={jobs}
          members={teamMembers}
          invitations={teamInvitations}
          teamReady={teamReady}
        />
      )}

      {/* Row 3: Integrated Data Table Card */}
      {!loading && !loadError && (
        <section aria-labelledby="recent-jobs-heading">
          {jobs.length === 0 ? (
            <EmptyState
              icon={FiBriefcase}
              rivePreset="empty-jobs"
              title="No jobs yet"
              description={
                writable
                  ? "Create a job posting to start screening."
                  : "No job postings yet."
              }
              action={
                writable ? (
                  <Button as={Link} to="/jobs/new" variant="primary">
                    <FiPlus className="h-4 w-4" aria-hidden="true" />
                    New job
                  </Button>
                ) : null
              }
            />
          ) : (
            <div className="surface-card rounded-[24px] overflow-hidden">
              <div className="px-5 py-4 border-b border-line space-y-3">
                <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
                  <div className="flex items-center gap-2.5 shrink-0">
                    <h2 id="recent-jobs-heading" className="text-base font-semibold text-ink">
                      Job postings
                    </h2>
                    <span className="rounded-full bg-surface-subtle border border-line px-2 py-0.5 text-xs font-medium text-ink-secondary tabular-nums">
                      {filteredAndSortedJobs.length}
                    </span>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <div className="w-full sm:w-56">
                      <label htmlFor="overview-search-input" className="sr-only">
                        Search job postings and required skills
                      </label>
                      <Input
                        id="overview-search-input"
                        type="search"
                        value={searchQuery}
                        onChange={handleSearchChange}
                        leadingIcon={FiSearch}
                        placeholder="Search..."
                        trailingAction={
                          searchQuery ? (
                            <button
                              type="button"
                              onClick={() => {
                                setSearchQuery("");
                                setCurrentPage(1);
                              }}
                              aria-label="Clear search query"
                              className="min-h-8 min-w-8 inline-flex items-center justify-center rounded-md text-ink-muted hover:text-ink hover:bg-surface-subtle transition-colors"
                            >
                              <FiX className="h-4 w-4" aria-hidden="true" />
                            </button>
                          ) : null
                        }
                      />
                    </div>

                    <div className="w-32">
                      <label htmlFor="overview-status-filter" className="sr-only">
                        Filter by job status
                      </label>
                      <Select
                        id="overview-status-filter"
                        value={statusFilter}
                        onChange={handleStatusChange}
                      >
                        <option value="all">All status</option>
                        <option value="active">Active</option>
                        <option value="archived">Archived</option>
                      </Select>
                    </div>

                    <div className="w-36">
                      <label htmlFor="overview-education-filter" className="sr-only">
                        Filter by minimum education
                      </label>
                      <Select
                        id="overview-education-filter"
                        value={educationFilter}
                        onChange={handleEducationChange}
                      >
                        <option value="all">All education</option>
                        {EDUCATION_LEVEL_OPTIONS.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </Select>
                    </div>

                    <div className="w-36">
                      <label htmlFor="overview-sort-by" className="sr-only">
                        Sort job postings
                      </label>
                      <Select
                        id="overview-sort-by"
                        value={sortBy}
                        onChange={handleSortChange}
                      >
                        {JOB_SORT_OPTIONS.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </Select>
                    </div>
                  </div>
                </div>

                {hasActiveFilters && (
                  <div
                    className="flex flex-wrap items-center gap-2 text-xs"
                    aria-label="Active filters"
                  >
                    {searchQuery.trim() && (
                      <button
                        type="button"
                        onClick={() => {
                          setSearchQuery("");
                          setCurrentPage(1);
                        }}
                        className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface-subtle px-2.5 py-0.5 text-xs font-medium text-ink-secondary hover:bg-surface-hover transition-colors"
                      >
                        <span>&ldquo;{searchQuery.trim()}&rdquo;</span>
                        <FiX className="h-3 w-3 text-ink-muted" aria-hidden="true" />
                      </button>
                    )}

                    {statusFilter !== "all" && (
                      <button
                        type="button"
                        onClick={() => {
                          setStatusFilter("all");
                          setCurrentPage(1);
                        }}
                        className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface-subtle px-2.5 py-0.5 text-xs font-medium text-ink-secondary hover:bg-surface-hover transition-colors capitalize"
                      >
                        <span>{statusFilter}</span>
                        <FiX className="h-3 w-3 text-ink-muted" aria-hidden="true" />
                      </button>
                    )}

                    {educationFilter !== "all" && (
                      <button
                        type="button"
                        onClick={() => {
                          setEducationFilter("all");
                          setCurrentPage(1);
                        }}
                        className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface-subtle px-2.5 py-0.5 text-xs font-medium text-ink-secondary hover:bg-surface-hover transition-colors"
                      >
                        <span>{formatJobEducationLabel(educationFilter)}</span>
                        <FiX className="h-3 w-3 text-ink-muted" aria-hidden="true" />
                      </button>
                    )}

                    <button
                      type="button"
                      onClick={handleClearFilters}
                      className="text-xs font-semibold text-danger-text hover:underline px-1.5"
                    >
                      Clear
                    </button>
                  </div>
                )}
              </div>

              {filteredAndSortedJobs.length === 0 ? (
                <EmptyState
                  icon={FiSearch}
                  rivePreset="empty-search"
                  title="No matching jobs"
                  description="Adjust or clear your filters."
                  action={
                    <Button type="button" variant="secondary" size="sm" onClick={handleClearFilters}>
                      Clear filters
                    </Button>
                  }
                  className="border-0 shadow-none rounded-none"
                />
              ) : (
                  <>
                    {/* Desktop Data Table */}
                    <div className="hidden md:block overflow-x-auto">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th scope="col" className="w-[27%]">Role</th>
                            <th scope="col" className="w-[15%]">Experience</th>
                            <th scope="col" className="w-[16%]">Education</th>
                            <th scope="col" className="w-[18%]">Skills</th>
                            <th scope="col" className="w-[11%] whitespace-nowrap">Created</th>
                            <th scope="col" className="w-[8%]">Status</th>
                            <th scope="col" className="w-[5%] text-right">
                              <span className="sr-only">Action</span>
                            </th>
                          </tr>
                        </thead>
                        <tbody>
                          {paginatedJobs.map((job) => {
                            const skills = Array.isArray(job.required_skills)
                              ? job.required_skills
                              : [];
                            const coveragePct =
                              skills.length === 0
                                ? 0
                                : Math.max(15, Math.min(100, Math.round((skills.length / maxSkillsCount) * 100)));

                            return (
                              <tr
                                key={job.id}
                                className="group hover:bg-surface-hover transition-colors align-middle"
                              >
                                <td>
                                  <div className="flex items-center gap-3 min-w-0">
                                    <span
                                      className="h-8 w-8 rounded-full bg-[#f4f5f6] border border-line text-[#111111] font-display text-xs font-semibold flex items-center justify-center shrink-0"
                                      aria-hidden="true"
                                    >
                                      {(job.title?.trim()?.[0] || "J").toUpperCase()}
                                    </span>
                                    <Link
                                      to={`/jobs/${job.id}`}
                                      className="font-semibold text-ink hover:text-brand transition-colors break-words min-w-0"
                                    >
                                      {job.title}
                                    </Link>
                                  </div>
                                </td>
                                <td className="whitespace-nowrap">
                                  <span className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-secondary">
                                    <span className="h-1.5 w-1.5 rounded-full bg-brand shrink-0" aria-hidden="true" />
                                    {formatExperienceRequirement(job.min_years_experience)}
                                  </span>
                                </td>
                                <td className="text-xs text-ink-secondary whitespace-nowrap">
                                  {formatJobEducationLabel(job.min_education_level)}
                                </td>
                                <td>
                                  <div className="flex items-center gap-2.5">
                                    <div
                                      className="h-1.5 w-20 rounded-full bg-surface-subtle overflow-hidden shrink-0"
                                      aria-hidden="true"
                                    >
                                      <div
                                        className={`h-full rounded-full transition-[width] duration-300 ${
                                          job.is_archived ? "bg-[#d4d7dd]" : "bg-[#059669]"
                                        }`}
                                        style={{ width: `${coveragePct}%` }}
                                      />
                                    </div>
                                    <span className="text-xs font-semibold text-ink tabular-nums">
                                      {skills.length}
                                    </span>
                                  </div>
                                </td>
                                <td className="whitespace-nowrap text-xs text-ink-muted tabular-nums">
                                  {formatJobDate(job.created_at)}
                                </td>
                                <td>
                                  <Badge variant={job.is_archived ? "neutral" : "success"}>
                                    {job.is_archived ? "Archived" : "Active"}
                                  </Badge>
                                </td>
                                <td className="text-right whitespace-nowrap">
                                  <Link
                                    to={`/jobs/${job.id}`}
                                    className="inline-flex items-center gap-1 rounded-full bg-[#f4f5f6] text-[#111111] group-hover:bg-[#111111] group-hover:text-white px-3 py-1 text-xs font-medium transition-colors"
                                  >
                                    {rowActionDesktop}
                                    <FiArrowRight className="h-3.5 w-3.5 group-hover:translate-x-0.5 transition-transform duration-150" aria-hidden="true" />
                                  </Link>
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>

                    {/* Mobile Stacked Cards */}
                    <ul className="md:hidden divide-y divide-line">
                      {paginatedJobs.map((job) => {
                        const skills = Array.isArray(job.required_skills)
                          ? job.required_skills
                          : [];
                        return (
                          <li key={job.id} className="p-4 space-y-2.5">
                            <div className="flex items-start justify-between gap-3">
                              <div className="min-w-0">
                                <Link
                                  to={`/jobs/${job.id}`}
                                  className="text-sm font-semibold text-ink hover:text-brand break-words"
                                >
                                  {job.title}
                                </Link>
                                <p className="font-mono text-[11px] text-ink-muted mt-0.5 tabular-nums">
                                  #{job.id} · {formatJobDate(job.created_at)}
                                </p>
                              </div>
                              <Badge variant={job.is_archived ? "neutral" : "success"} className="shrink-0">
                                {job.is_archived ? "Archived" : "Active"}
                              </Badge>
                            </div>
                            <div className="flex flex-wrap items-center gap-3 text-xs text-ink-muted tabular-nums">
                              <span>{formatExperienceRequirement(job.min_years_experience)}</span>
                              <span>·</span>
                              <span>{formatJobEducationLabel(job.min_education_level)}</span>
                              <span>·</span>
                              <span>{skills.length} skills</span>
                            </div>
                            <div className="pt-1">
                              <Link
                                to={`/jobs/${job.id}`}
                                className="inline-flex items-center gap-1 text-xs font-semibold text-brand hover:text-brand-hover"
                              >
                                {rowActionMobile}
                                <FiArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                              </Link>
                            </div>
                          </li>
                        );
                      })}
                    </ul>

                    {/* Apex Numbered Pagination Footer */}
                    {totalPages > 1 && (
                      <nav
                        aria-label="Job postings pagination"
                        className="px-5 py-3.5 border-t border-line flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs"
                      >
                        <span className="text-ink-muted tabular-nums">
                          Page <strong className="font-semibold text-ink">{safePage}</strong> of{" "}
                          {totalPages}
                        </span>

                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            disabled={safePage <= 1}
                            aria-label="Previous page"
                            onClick={() => setCurrentPage(Math.max(1, safePage - 1))}
                            className="inline-flex items-center justify-center h-8 w-8 rounded-full border border-line bg-surface text-ink-secondary hover:bg-surface-hover disabled:opacity-45 disabled:cursor-not-allowed transition-colors"
                          >
                            <FiChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                          </button>

                          {pageNumbers.map((entry) =>
                            typeof entry === "string" ? (
                              <span key={entry} className="px-1 text-ink-muted select-none">
                                …
                              </span>
                            ) : (
                              <button
                                key={entry}
                                type="button"
                                aria-current={entry === safePage ? "page" : undefined}
                                onClick={() => setCurrentPage(entry)}
                                className={`h-8 w-8 rounded-full text-xs font-semibold tabular-nums transition-colors ${
                                  entry === safePage
                                    ? "bg-[#111111] text-white shadow-2xs"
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
                            aria-label="Next page"
                            onClick={() => setCurrentPage(Math.min(totalPages, safePage + 1))}
                            className="inline-flex items-center justify-center h-8 w-8 rounded-full border border-line bg-surface text-ink-secondary hover:bg-surface-hover disabled:opacity-45 disabled:cursor-not-allowed transition-colors"
                          >
                            <FiChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
                          </button>
                        </div>
                      </nav>
                    )}
                  </>
                )}
              </div>
          )}
        </section>
      )}
    </div>
  );
}
