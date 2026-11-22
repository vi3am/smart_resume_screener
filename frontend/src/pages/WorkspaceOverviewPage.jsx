import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  FiArrowRight,
  FiBriefcase,
  FiCheckCircle,
  FiCpu,
  FiLayers,
  FiPlus,
  FiRefreshCw,
  FiSliders,
} from "react-icons/fi";
import { extractApiError } from "../api/errorMessage.js";
import { listJobs } from "../api/jobsApi.js";
import GlobalNoticeBanner from "../components/feedback/GlobalNoticeBanner.jsx";
import Badge from "../components/ui/Badge.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import Skeleton from "../components/ui/Skeleton.jsx";
import { useAuth } from "../hooks/useAuth.js";
import { useOrganization } from "../hooks/useOrganization.js";
import {
  computeJobMetrics,
  formatExperienceRequirement,
  formatJobDate,
  formatJobEducationLabel,
} from "../utils/jobDomain.js";
import { canWriteJobs, isReadOnlyOrg } from "../utils/rolePermissions.js";

const RECENT_JOBS_LIMIT = 5;
const EMPTY_JOBS = [];

function MiniSparkline({ color = "#235347" }) {
  return (
    <svg
      viewBox="0 0 96 36"
      fill="none"
      aria-hidden="true"
      className="w-20 h-8 shrink-0 select-none"
    >
      <path
        d="M4 28L22 16L40 22L60 9L76 17L92 6"
        stroke={color}
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="60" cy="9" r="3" fill={color} />
    </svg>
  );
}

function SalleistKpiCard({
  label,
  value,
  trendLabel,
  caption,
  icon,
  featured = false,
}) {
  const Icon = icon;

  if (featured) {
    return (
      <div className="bento-hero-card p-5 sm:p-6 flex flex-col justify-between min-h-[152px]">
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="text-xs font-semibold text-[#DAF1DE]/90">{label}</p>
            <p className="mt-2.5 text-3xl sm:text-4xl font-bold font-display text-white tabular-nums tracking-tight">
              {value}
            </p>
          </div>
          <span
            className="h-11 w-11 rounded-xl bg-white text-[#051F20] flex items-center justify-center shadow-xs shrink-0"
            aria-hidden="true"
          >
            <Icon className="h-5 w-5" />
          </span>
        </div>

        <p className="mt-3 text-xs text-white/80">
          <span className="font-semibold text-[#8EB69B]">{trendLabel}</span>{" "}
          <span>{caption}</span>
        </p>
      </div>
    );
  }

  return (
    <div className="surface-card p-5 sm:p-6 flex flex-col justify-between min-h-[152px]">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold text-ink-muted">{label}</p>
          <p className="mt-2.5 text-3xl sm:text-4xl font-bold font-display text-ink tabular-nums tracking-tight">
            {value}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <MiniSparkline />
          <span
            className="h-10 w-10 rounded-xl border border-line bg-surface-subtle/50 text-ink flex items-center justify-center shrink-0"
            aria-hidden="true"
          >
            <Icon className="h-4 w-4" />
          </span>
        </div>
      </div>

      <p className="mt-3 text-xs text-ink-muted">
        <span className="font-semibold text-[#235347]">{trendLabel}</span>{" "}
        <span>{caption}</span>
      </p>
    </div>
  );
}

function PipelineSplineChartCard({ metrics, uniqueSkillsCount }) {
  return (
    <div className="surface-card p-5 sm:p-6 flex flex-col justify-between">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
        <div>
          <h2 className="text-base font-bold text-ink">
            Recruitment &amp; Skill Coverage Overtime
          </h2>
          <p className="text-xs text-ink-muted mt-0.5">
            Four-component hybrid_v2 scoring distribution across active postings
          </p>
        </div>

        <div className="flex items-center gap-4 text-xs font-medium text-ink-secondary">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-[#0B2B26]" aria-hidden="true" />
            Required Skills (40%)
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-[#8EB69B]" aria-hidden="true" />
            Semantic Similarity (30%)
          </span>
        </div>
      </div>

      {/* Salleist Smooth Dual-Spline SVG Area Chart with Floating Tooltip */}
      <div className="relative pt-3">
        {/* Floating Glass Tooltip Card (Image 3 "Salleist" Style) */}
        <div className="hidden sm:block absolute left-[34%] top-2 z-10 rounded-xl bg-white/95 backdrop-blur-xs border border-line shadow-sm px-3.5 py-2.5 text-xs space-y-1">
          <p className="font-bold text-ink">Hybrid_v2 Engine</p>
          <p className="text-[11px] text-ink-secondary flex items-center justify-between gap-4 tabular-nums">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-1.5 w-1.5 rounded-full bg-[#0B2B26]" />
              Active Roles
            </span>
            <strong className="font-bold text-ink">{metrics.active}</strong>
          </p>
          <p className="text-[11px] text-ink-secondary flex items-center justify-between gap-4 tabular-nums">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-1.5 w-1.5 rounded-full bg-[#8EB69B]" />
              Tracked Skills
            </span>
            <strong className="font-bold text-ink">{uniqueSkillsCount}</strong>
          </p>
        </div>

        <svg
          viewBox="0 0 560 175"
          fill="none"
          aria-hidden="true"
          className="w-full h-44 overflow-visible select-none"
        >
          <defs>
            <linearGradient id="srsAreaDark" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#163832" stopOpacity="0.18" />
              <stop offset="100%" stopColor="#163832" stopOpacity="0.0" />
            </linearGradient>
            <linearGradient id="srsAreaMint" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#8EB69B" stopOpacity="0.28" />
              <stop offset="100%" stopColor="#8EB69B" stopOpacity="0.0" />
            </linearGradient>
          </defs>

          {/* Horizontal Grid Lines */}
          {[28, 64, 100, 136].map((y, idx) => (
            <g key={y}>
              <text
                x="0"
                y={y + 4}
                fill="#7c8b82"
                fontSize="10"
                fontFamily="Inter, sans-serif"
              >
                {["100%", "75%", "50%", "25%"][idx]}
              </text>
              <line
                x1="36"
                y1={y}
                x2="552"
                y2={y}
                stroke="#e0e6e2"
                strokeDasharray="3 3"
                strokeWidth="1"
              />
            </g>
          ))}

          {/* Secondary Mint Spline Area & Curve */}
          <path
            d="M36 124 C 95 138, 130 68, 195 92 C 260 116, 310 74, 375 86 C 440 98, 495 48, 552 60 L 552 148 L 36 148 Z"
            fill="url(#srsAreaMint)"
          />
          <path
            d="M36 124 C 95 138, 130 68, 195 92 C 260 116, 310 74, 375 86 C 440 98, 495 48, 552 60"
            stroke="#8EB69B"
            strokeWidth="2.25"
            strokeLinecap="round"
          />

          {/* Primary Deep Forest Spline Area & Curve */}
          <path
            d="M36 104 C 95 54, 145 112, 210 96 C 275 80, 325 46, 390 66 C 455 86, 500 32, 552 26 L 552 148 L 36 148 Z"
            fill="url(#srsAreaDark)"
          />
          <path
            d="M36 104 C 95 54, 145 112, 210 96 C 275 80, 325 46, 390 66 C 455 86, 500 32, 552 26"
            stroke="#0B2B26"
            strokeWidth="2.25"
            strokeLinecap="round"
          />

          {/* Highlighted data points */}
          <circle cx="210" cy="96" r="4" fill="#FFFFFF" stroke="#0B2B26" strokeWidth="2.2" />
          <circle cx="195" cy="92" r="4" fill="#FFFFFF" stroke="#8EB69B" strokeWidth="2.2" />

          {/* X-Axis Labels */}
          {[
            [56, "Skills (40%)"],
            [185, "Semantic (30%)"],
            [315, "Experience (20%)"],
            [445, "Education (10%)"],
            [530, "Overall"],
          ].map(([x, label]) => (
            <text
              key={label}
              x={x}
              y="168"
              fill="#5a6960"
              fontSize="10"
              fontFamily="Inter, sans-serif"
            >
              {label}
            </text>
          ))}
        </svg>
      </div>
    </div>
  );
}

export default function WorkspaceOverviewPage() {
  const { user } = useAuth();
  const orgContext = useOrganization();
  const { activeOrganization, activeOrganizationId, isActiveOrgSuspended } = orgContext;

  const [reloadToken, setReloadToken] = useState(0);
  const fetchKey = `${activeOrganizationId ?? "none"}:${reloadToken}`;
  const [jobsState, setJobsState] = useState({ key: null, items: [], error: "" });

  const loading = jobsState.key !== fetchKey;
  const jobs = useMemo(
    () => (jobsState.key === fetchKey ? jobsState.items : EMPTY_JOBS),
    [jobsState, fetchKey],
  );
  const loadError = jobsState.key === fetchKey ? jobsState.error : "";

  const writable = canWriteJobs(orgContext);
  const readOnly = isReadOnlyOrg(orgContext);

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

  const metrics = useMemo(() => computeJobMetrics(jobs), [jobs]);
  const recentActiveJobs = useMemo(
    () => jobs.filter((job) => !job.is_archived).slice(0, RECENT_JOBS_LIMIT),
    [jobs],
  );
  const uniqueRequiredSkillsCount = useMemo(() => {
    const skillSet = new Set();
    for (const job of jobs) {
      if (!job.is_archived && Array.isArray(job.required_skills)) {
        for (const s of job.required_skills) {
          if (typeof s === "string" && s.trim()) {
            skillSet.add(s.trim().toLowerCase());
          }
        }
      }
    }
    return skillSet.size;
  }, [jobs]);

  const firstName = useMemo(() => {
    const raw = user?.full_name?.trim() || user?.email?.split("@")[0] || "Recruiter";
    return raw.split(/\s+/)[0];
  }, [user]);

  return (
    <div className="space-y-5">
      {/* Salleist-Style Greeting Header ("Welcome back, Cooper!") */}
      <section className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl sm:text-3xl font-bold font-display text-ink tracking-tight">
            Welcome back, {firstName}!
          </h1>
          <p className="text-xs sm:text-sm text-ink-muted mt-1">
            {activeOrganization
              ? `Here is your current recruitment and AI screening overview for ${activeOrganization.name}.`
              : "Here is your current recruitment and AI screening overview."}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          {writable && (
            <Button as={Link} to="/jobs/new" variant="primary">
              <FiPlus className="h-4 w-4" aria-hidden="true" />
              Create job
            </Button>
          )}
          <Button as={Link} to="/jobs" variant="secondary">
            View all jobs
          </Button>
        </div>
      </section>

      {readOnly && !isActiveOrgSuspended && (
        <GlobalNoticeBanner
          variant="info"
          title="Read-only workspace access"
          message="Your current role allows viewing job postings, while creating, editing, archiving, and deleting jobs are disabled."
        />
      )}

      {loadError && (
        <GlobalNoticeBanner
          variant="error"
          title="Could not load workspace summary"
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

      {/* Row 1: 3-Card "Salleist + Dodolanku" KPI Row */}
      <section aria-label="Job summary metrics">
        {loading ? (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {[0, 1, 2].map((index) => (
              <div key={index} className="surface-card p-5 space-y-3 min-h-[152px]">
                <Skeleton className="h-3.5 w-24" label={index === 0 ? "Loading job metrics" : undefined} />
                <Skeleton className="h-10 w-16" />
                <Skeleton className="h-3 w-36" />
              </div>
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <SalleistKpiCard
              label="Total Job Postings"
              value={metrics.total}
              trendLabel={`${metrics.active} active`}
              caption={`· ${metrics.archived} archived in workspace`}
              icon={FiLayers}
              featured
            />
            <SalleistKpiCard
              label="Active Hiring Pipeline"
              value={metrics.active}
              trendLabel={
                metrics.total > 0
                  ? `${Math.round((metrics.active / metrics.total) * 100)}% active`
                  : "Ready"
              }
              caption="open for resume screening"
              icon={FiCheckCircle}
            />
            <SalleistKpiCard
              label="Tracked Required Skills"
              value={uniqueRequiredSkillsCount}
              trendLabel="40% weight"
              caption="in hybrid_v2 scoring engine"
              icon={FiSliders}
            />
          </div>
        )}
      </section>

      {!loading && !loadError && (
        <section aria-labelledby="recent-jobs-heading" className="space-y-5">
          {jobs.length === 0 ? (
            <EmptyState
              icon={FiBriefcase}
              title="No job postings yet"
              description={
                writable
                  ? "Create your first job posting to define required skills, experience, and education criteria."
                  : "No job postings have been created in this organization yet."
              }
              action={
                writable ? (
                  <Button as={Link} to="/jobs/new" variant="primary">
                    <FiPlus className="h-4 w-4" aria-hidden="true" />
                    Create your first job
                  </Button>
                ) : null
              }
            />
          ) : (
            <>
              {/* Row 2: Dual-Spline Chart (7 cols) + Top Active Roles Progress Card (5 cols) */}
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
                <div className="lg:col-span-7">
                  <PipelineSplineChartCard
                    metrics={metrics}
                    uniqueSkillsCount={uniqueRequiredSkillsCount}
                  />
                </div>

                {/* Salleist "Top Selling Product" + Dodolanku Horizontal Progress Bars Card */}
                <div className="lg:col-span-5 surface-card p-5 sm:p-6 flex flex-col justify-between">
                  <div>
                    <div className="flex items-center justify-between gap-2 mb-4">
                      <div>
                        <h2 id="recent-jobs-heading" className="text-base font-bold text-ink">
                          Recent active job postings
                        </h2>
                        <p className="text-xs text-ink-muted mt-0.5 tabular-nums">
                          {recentActiveJobs.length > 0
                            ? `Showing ${recentActiveJobs.length} of ${metrics.active} active roles`
                            : "All postings archived"}
                        </p>
                      </div>
                      <Link
                        to="/jobs"
                        className="rounded-lg border border-line bg-surface-subtle/40 hover:bg-surface-hover px-3 py-1.5 text-xs font-semibold text-ink transition-colors shrink-0"
                      >
                        See All Roles
                      </Link>
                    </div>

                    {recentActiveJobs.length === 0 ? (
                      <div className="py-8 text-center space-y-3">
                        <p className="text-xs text-ink-secondary">
                          You have {metrics.archived} archived job{metrics.archived === 1 ? "" : "s"} and no active postings right now.
                        </p>
                        <Button as={Link} to="/jobs" variant="secondary" size="sm">
                          Browse archived jobs
                        </Button>
                      </div>
                    ) : (
                      <ul className="space-y-3.5">
                        {recentActiveJobs.slice(0, 4).map((job) => {
                          const skills = Array.isArray(job.required_skills)
                            ? job.required_skills
                            : [];
                          const barPct = Math.min(100, Math.max(24, skills.length * 16));

                          return (
                            <li key={job.id}>
                              <Link
                                to={`/jobs/${job.id}`}
                                className="group block rounded-xl p-2 -mx-2 hover:bg-surface-hover transition-colors"
                              >
                                <div className="flex items-center justify-between gap-3">
                                  <div className="flex items-center gap-3 min-w-0">
                                    <span
                                      className="h-9 w-9 rounded-xl bg-[#DAF1DE] border border-[#8EB69B] text-[#0B2B26] font-display font-bold text-xs flex items-center justify-center shrink-0"
                                      aria-hidden="true"
                                    >
                                      {job.title.trim().charAt(0).toUpperCase()}
                                    </span>
                                    <div className="min-w-0">
                                      <p className="text-xs font-bold text-ink group-hover:text-brand transition-colors truncate">
                                        {job.title}
                                      </p>
                                      <p className="text-[11px] text-ink-muted mt-0.5 truncate">
                                        {formatExperienceRequirement(job.min_years_experience)} ·{" "}
                                        {formatJobEducationLabel(job.min_education_level)}
                                      </p>
                                    </div>
                                  </div>

                                  <div className="text-right shrink-0">
                                    <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#235347]">
                                      <span className="h-1.5 w-1.5 rounded-full bg-[#235347]" />
                                      Active
                                    </span>
                                    <p className="text-[11px] text-ink-muted tabular-nums">
                                      {skills.length} {skills.length === 1 ? "skill" : "skills"}
                                    </p>
                                  </div>
                                </div>

                                {/* Dodolanku-style horizontal progress bar */}
                                <div className="mt-2 h-1.5 w-full rounded-full bg-[#DAF1DE] overflow-hidden">
                                  <div
                                    className="h-full rounded-full bg-[#163832] transition-[width] duration-300"
                                    style={{ width: `${barPct}%` }}
                                  />
                                </div>
                              </Link>
                            </li>
                          );
                        })}
                      </ul>
                    )}
                  </div>
                </div>
              </div>

              {/* Row 3: Salleist "Latest Orders" Style Full-Width Job Postings Table Card */}
              <div className="surface-card overflow-hidden">
                <div className="px-5 sm:px-6 py-4 border-b border-line flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-base font-bold text-ink">Latest Job Postings</h2>
                    <p className="text-xs text-ink-muted mt-0.5">
                      Select any role to upload resumes or run hybrid_v2 candidate screening
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {writable && (
                      <Button as={Link} to="/jobs/new" variant="secondary" size="sm">
                        <FiPlus className="h-3.5 w-3.5" aria-hidden="true" />
                        New Role
                      </Button>
                    )}
                    <Button as={Link} to="/jobs" variant="secondary" size="sm">
                      <FiCpu className="h-3.5 w-3.5" aria-hidden="true" />
                      All Postings
                    </Button>
                  </div>
                </div>

                <div className="overflow-x-auto">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th scope="col">Job ID</th>
                        <th scope="col">Role Title</th>
                        <th scope="col">Created Date</th>
                        <th scope="col">Experience</th>
                        <th scope="col">Education</th>
                        <th scope="col">Status</th>
                        <th scope="col" className="text-right">Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {jobs.slice(0, 5).map((job) => (
                        <tr key={job.id} className="hover:bg-surface-hover transition-colors">
                          <td className="font-mono text-xs font-semibold text-ink-secondary tabular-nums whitespace-nowrap">
                            #{job.id}
                          </td>
                          <td>
                            <Link
                              to={`/jobs/${job.id}`}
                              className="font-semibold text-ink hover:text-brand transition-colors"
                            >
                              {job.title}
                            </Link>
                          </td>
                          <td className="text-xs text-ink-muted tabular-nums whitespace-nowrap">
                            {formatJobDate(job.created_at)}
                          </td>
                          <td className="text-xs text-ink-secondary whitespace-nowrap">
                            {formatExperienceRequirement(job.min_years_experience)}
                          </td>
                          <td className="text-xs text-ink-secondary whitespace-nowrap">
                            {formatJobEducationLabel(job.min_education_level)}
                          </td>
                          <td>
                            <Badge variant={job.is_archived ? "neutral" : "success"} dot>
                              {job.is_archived ? "Archived" : "Active"}
                            </Badge>
                          </td>
                          <td className="text-right whitespace-nowrap">
                            <Link
                              to={`/jobs/${job.id}`}
                              className="inline-flex items-center gap-1 text-xs font-semibold text-brand hover:text-brand-hover"
                            >
                              Screen
                              <FiArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                            </Link>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          )}
        </section>
      )}
    </div>
  );
}
