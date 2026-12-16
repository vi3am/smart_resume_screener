import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  LuArchive,
  LuArrowRight,
  LuArrowUpRight,
  LuBriefcaseBusiness,
  LuChevronLeft,
  LuChevronRight,
  LuCircleAlert,
  LuCircleCheck,
  LuLayers,
  LuPlus,
  LuRefreshCw,
  LuSearch,
  LuSparkles,
  LuUsers,
  LuX,
} from "react-icons/lu";
import { extractApiError } from "../api/errorMessage.js";
import { getJobQuota, listJobs } from "../api/jobsApi.js";
import {
  listOrganizationInvitations,
  listOrganizationMembers,
} from "../api/organizationsApi.js";
import RoleDashboardHeader from "../components/dashboard/RoleDashboardHeader.jsx";
import RoleDashboardWorkbench from "../components/dashboard/RoleDashboardWorkbench.jsx";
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
  deriveJobQuotaSummary,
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

const KPI_TONES = {
  neutral: {
    iconWrap: "bg-[#f2f2ee] text-[#111111] border border-[#e6e6e1]",
    pill: "bg-[#f7f7f5] border-[#e6e6e1] text-[#595959]",
    arrow: "text-[#6b6b6b]",
  },
  muted: {
    iconWrap: "bg-[#111111] text-white",
    pill: "bg-[#f2f2ee] border-[#e2e2dc] text-[#595959]",
    arrow: "text-[#7c7c79]",
  },
  emerald: {
    iconWrap: "bg-[#111111] text-white",
    pill: "bg-[#f3f6f4] border-[#d5e0d9] text-[#254d3b]",
    arrow: "text-[#2d6a4f]",
  },
};

function KpiStatCard({ label, value, pillText, icon, tone = "neutral" }) {
  const Icon = icon;
  const palette = KPI_TONES[tone] ?? KPI_TONES.neutral;
  const isAccentPill = tone === "emerald" || tone === "muted";

  return (
    <div className="surface-card rounded-[16px] p-4 sm:p-4.5 flex flex-col justify-between gap-2.5 hover:border-[#d0d0c9] transition-colors">
      <div className="flex items-center justify-between gap-3">
        <p className="text-[13px] font-medium text-[#595959] leading-tight">{label}</p>
        <span
          className={`h-8 w-8 rounded-full flex items-center justify-center shrink-0 ${palette.iconWrap}`}
          aria-hidden="true"
        >
          <Icon className="h-3.5 w-3.5" />
        </span>
      </div>

      <p className="text-[26px] font-semibold font-display text-[#111111] tabular-nums tracking-[-0.035em] leading-none">
        {value}
      </p>

      {isAccentPill ? (
        <span
          className={`inline-flex items-center self-start gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium tabular-nums ${palette.pill}`}
        >
          <LuArrowUpRight className={`h-3 w-3 ${palette.arrow}`} aria-hidden="true" />
          <span>{pillText}</span>
        </span>
      ) : (
        <span className="inline-flex items-center gap-1 text-xs font-medium text-[#6b6b6b] tabular-nums">
          <LuArrowUpRight className={`h-3.5 w-3.5 ${palette.arrow}`} aria-hidden="true" />
          <span>{pillText}</span>
        </span>
      )}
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
  const [jobsState, setJobsState] = useState({
    key: null,
    items: [],
    quota: null,
    error: "",
  });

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
  const jobQuota = jobsState.key === fetchKey ? jobsState.quota : null;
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
          "Unable to load workspace job metrics right now.",
        );
        setJobsState({ key: fetchKey, items: [], quota: null, error: parsed.message });
      }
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
  const quotaSummary = useMemo(
    () => deriveJobQuotaSummary(jobQuota, jobs, writable),
    [jobQuota, jobs, writable],
  );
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
    <div className="space-y-4">
      <RoleDashboardHeader
        role={normalizedRole}
        writable={writable}
        isSuspended={isActiveOrgSuspended}
        jobQuota={!loading && !loadError ? quotaSummary : null}
      />

      {!loading && loadError ? (
        <section
          aria-label="Workspace load error"
          role="alert"
          className="surface-card rounded-[16px] px-6 py-9 sm:py-10 text-center flex flex-col items-center"
        >
          <span
            className="h-11 w-11 rounded-2xl bg-[#fef2f2] border border-[#fecaca] text-[#dc2626] flex items-center justify-center mb-3.5"
            aria-hidden="true"
          >
            <LuCircleAlert className="h-5 w-5" />
          </span>
          <h2 className="text-base font-semibold text-[#111111]">
            Couldn&apos;t load workspace data
          </h2>
          <p className="text-[13px] text-[#595959] mt-1.5 max-w-md leading-relaxed">
            {loadError}
          </p>
          <div className="mt-4">
            <Button
              type="button"
              variant="primary"
              size="sm"
              onClick={() => setReloadToken((token) => token + 1)}
              className="rounded-full! bg-[#111111]! hover:bg-black! border-transparent! text-white! font-medium px-5 shadow-none!"
            >
              <LuRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Try again
            </Button>
          </div>
        </section>
      ) : (
        /* Row 1: Compact 4-Column Horizontal Metric Cards */
        <section aria-label="Job summary metrics">
          {loading ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
              {[0, 1, 2, 3].map((index) => (
                <div
                  key={index}
                  className="surface-card rounded-[16px] p-4 sm:p-4.5 flex flex-col justify-between gap-2.5 min-h-[108px]"
                >
                  <div className="flex items-center justify-between gap-3">
                    <Skeleton className="h-3.5 w-20" label={index === 0 ? "Loading job metrics" : undefined} />
                    <Skeleton className="h-8 w-8 rounded-full" />
                  </div>
                  <Skeleton className="h-6 w-14" />
                  <Skeleton className="h-3 w-20" />
                </div>
              ))}
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
              <KpiStatCard
                label="Job quota"
                value={`${quotaSummary.usedCount} / ${quotaSummary.maxJobs}`}
                pillText={
                  quotaSummary.isAtLimit
                    ? "Limit reached"
                    : `${quotaSummary.remaining} ${quotaSummary.remaining === 1 ? "slot" : "slots"} left`
                }
                icon={LuLayers}
                tone={quotaSummary.isAtLimit ? "muted" : "neutral"}
              />
              <KpiStatCard
                label="Active pipeline"
                value={metrics.active}
                pillText={`${activePct}% active`}
                icon={LuCircleCheck}
                tone={activePct > 0 ? "emerald" : "muted"}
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
                  icon={LuUsers}
                  tone="neutral"
                />
              ) : (
                <KpiStatCard
                  label="Archived jobs"
                  value={metrics.archived}
                  pillText={`${archivedPct}% archived`}
                  icon={LuArchive}
                  tone="neutral"
                />
              )}
              <KpiStatCard
                label="Tracked skills"
                value={uniqueRequiredSkillsCount}
                pillText="40% weight"
                icon={LuSparkles}
                tone="neutral"
              />
            </div>
          )}
        </section>
      )}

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
              icon={LuBriefcaseBusiness}
              rivePreset="empty-jobs"
              title="No jobs yet"
              description={
                writable
                  ? "Create a job posting to start screening."
                  : "No job postings yet."
              }
              action={
                writable ? (
                  <Button
                    as={Link}
                    to="/jobs/new"
                    variant="primary"
                    className="rounded-full! bg-[#111111]! hover:bg-black! border-transparent! text-white! font-medium px-5 shadow-none!"
                  >
                    <LuPlus className="h-4 w-4" aria-hidden="true" />
                    New job
                  </Button>
                ) : null
              }
            />
          ) : (
            <div className="surface-card rounded-[16px] overflow-hidden">
              <div className="px-5 py-3.5 border-b border-line space-y-2.5">
                <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
                  <div className="flex items-center gap-2.5 shrink-0">
                    <h2 id="recent-jobs-heading" className="text-base font-semibold text-ink">
                      Job postings
                    </h2>
                    <span className="rounded-full bg-[#f2f2ee] border border-[#e6e6e1] px-2.5 py-0.5 text-xs font-medium text-[#595959] tabular-nums">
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
                        leadingIcon={LuSearch}
                        placeholder="Search..."
                        className="min-h-9 rounded-[10px]! border-[#e2e2dc]! bg-[#fafaf8]! focus:bg-white!"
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
                              <LuX className="h-4 w-4" aria-hidden="true" />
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
                        className="min-h-9 rounded-[10px]! border-[#e2e2dc]! bg-[#fafaf8]! focus:bg-white!"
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
                        className="min-h-9 rounded-[10px]! border-[#e2e2dc]! bg-[#fafaf8]! focus:bg-white!"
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
                        className="min-h-9 rounded-[10px]! border-[#e2e2dc]! bg-[#fafaf8]! focus:bg-white!"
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
                        <LuX className="h-3 w-3 text-ink-muted" aria-hidden="true" />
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
                        <LuX className="h-3 w-3 text-ink-muted" aria-hidden="true" />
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
                        <LuX className="h-3 w-3 text-ink-muted" aria-hidden="true" />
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
                  icon={LuSearch}
                  rivePreset="empty-search"
                  title="No matching jobs"
                  description="Adjust or clear your filters."
                  action={
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      onClick={handleClearFilters}
                      className="rounded-full! border-[#e2e2dc]! bg-white! hover:bg-[#f7f7f5]! text-[#111111]! font-medium px-4 shadow-none!"
                    >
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
                            <th scope="col" className="min-w-[220px]">Role</th>
                            <th scope="col" className="whitespace-nowrap">Experience</th>
                            <th scope="col" className="whitespace-nowrap">Education</th>
                            <th scope="col" className="whitespace-nowrap">Skills</th>
                            <th scope="col" className="whitespace-nowrap">Created</th>
                            <th scope="col" className="whitespace-nowrap">Status</th>
                            <th scope="col" className="text-right whitespace-nowrap">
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
                                      className={`h-8 w-8 rounded-[10px] border flex items-center justify-center shrink-0 ${
                                        job.is_archived
                                          ? "bg-[#f7f7f5] border-[#e6e6e1] text-[#8a8a85]"
                                          : "bg-[#f7f7f5] border-[#e6e6e1] text-[#111111]"
                                      }`}
                                      aria-hidden="true"
                                    >
                                      {job.is_archived ? (
                                        <LuArchive className="h-3.5 w-3.5" />
                                      ) : (
                                        <LuBriefcaseBusiness className="h-3.5 w-3.5" />
                                      )}
                                    </span>
                                    <Link
                                      to={`/jobs/${job.id}`}
                                      className="font-semibold text-ink hover:text-black hover:underline underline-offset-2 transition-colors break-words min-w-0"
                                    >
                                      {job.title}
                                    </Link>
                                  </div>
                                </td>
                                <td className="whitespace-nowrap">
                                  <span className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-secondary">
                                    <span
                                      className={`h-1.5 w-1.5 rounded-full shrink-0 ${
                                        job.is_archived ? "bg-[#b8b8b2]" : "bg-[#111111]"
                                      }`}
                                      aria-hidden="true"
                                    />
                                    {formatExperienceRequirement(job.min_years_experience)}
                                  </span>
                                </td>
                                <td className="text-xs text-ink-secondary whitespace-nowrap">
                                  {formatJobEducationLabel(job.min_education_level)}
                                </td>
                                <td>
                                  <div className="flex items-center gap-2.5">
                                    <div
                                      className="h-1.5 w-20 rounded-full bg-[#f2f2ee] overflow-hidden shrink-0"
                                      aria-hidden="true"
                                    >
                                      <div
                                        className={`h-full rounded-full transition-[width] duration-300 ${
                                          job.is_archived ? "bg-[#d8d8d2]" : "bg-[#111111]"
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
                                  <Badge variant={job.is_archived ? "neutral" : "success"} dot>
                                    {job.is_archived ? "Archived" : "Active"}
                                  </Badge>
                                </td>
                                <td className="text-right whitespace-nowrap">
                                  <Link
                                    to={`/jobs/${job.id}`}
                                    className="inline-flex items-center gap-1 rounded-full bg-[#f7f7f5] border border-[#e6e6e1] text-[#111111] group-hover:bg-[#111111] group-hover:border-[#111111] group-hover:text-white px-3 py-1 text-xs font-medium transition-colors"
                                  >
                                    {rowActionDesktop}
                                    <LuArrowRight className="h-3.5 w-3.5 group-hover:translate-x-0.5 transition-transform duration-150" aria-hidden="true" />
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
                              <Badge variant={job.is_archived ? "neutral" : "success"} dot className="shrink-0">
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
                                className="inline-flex items-center gap-1 text-xs font-semibold text-[#111111] hover:text-black"
                              >
                                {rowActionMobile}
                                <LuArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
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
                        className="px-5 py-3 border-t border-line flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs"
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
                            <LuChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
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
                            <LuChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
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
