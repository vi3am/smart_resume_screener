import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import {
  LuArchive,
  LuArrowLeft,
  LuArrowRight,
  LuBriefcaseBusiness,
  LuClock,
  LuCpu,
  LuFileText,
  LuGraduationCap,
  LuPencil,
  LuRefreshCw,
  LuRotateCcw,
  LuSparkles,
  LuTrash2,
  LuUpload,
} from "react-icons/lu";
import { listJobDecisions } from "../api/decisionsApi.js";
import { extractApiError } from "../api/errorMessage.js";
import { deleteJob, getJob, setJobArchived } from "../api/jobsApi.js";
import GlobalNoticeBanner from "../components/feedback/GlobalNoticeBanner.jsx";
import JobResumesSection from "../components/resumes/JobResumesSection.jsx";
import JobScreeningSection from "../components/screening/JobScreeningSection.jsx";
import Badge from "../components/ui/Badge.jsx";
import Button from "../components/ui/Button.jsx";
import ConfirmDialog from "../components/ui/ConfirmDialog.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import Skeleton from "../components/ui/Skeleton.jsx";
import { consumeOneTimeLocationFlag } from "../context/authValidation.js";
import { useOrganization } from "../hooks/useOrganization.js";
import {
  formatExperienceRequirement,
  formatJobDate,
  formatJobEducationLabel,
} from "../utils/jobDomain.js";
import { normalizeRoleKey, resolveDefaultJobTab } from "../utils/roleExperience.js";
import { canDeleteJobs, canWriteJobs } from "../utils/rolePermissions.js";
import { handleHorizontalTabKeyDown } from "../utils/tabKeyboard.js";

export default function JobDetailPage() {
  const { jobId } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const orgContext = useOrganization();
  const { activeOrganization, activeOrganizationId, activeRole } = orgContext;

  const initialLocationJob =
    location.state?.initialJob && String(location.state.initialJob.id) === String(jobId ?? "")
      ? location.state.initialJob
      : null;

  const [reloadToken, setReloadToken] = useState(0);
  const fetchKey = `${activeOrganizationId ?? "none"}:${jobId ?? "none"}:${reloadToken}`;
  const [jobState, setJobState] = useState(() => ({
    key: initialLocationJob ? fetchKey : null,
    job: initialLocationJob,
    error: "",
    notFound: false,
  }));

  const [statusNotice, setStatusNotice] = useState(() =>
    typeof location.state?.jobNotice === "string" ? location.state.jobNotice : "",
  );
  const [actionError, setActionError] = useState("");
  const [archiving, setArchiving] = useState(false);

  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");
  const [searchParams, setSearchParams] = useSearchParams();
  const [selectedTabState, setSelectedTabState] = useState({
    scopeKey: null,
    tab: null,
  });
  const [inspectedMetaState, setInspectedMetaState] = useState({
    scopeKey: null,
    id: null,
    screeningResult: null,
    activeWeights: null,
  });

  const [sharedResumesState, setSharedResumesState] = useState({
    scopeKey: null,
    items: [],
  });
  const [resumeMutationVersion, setResumeMutationVersion] = useState(0);
  const [selectedResumeState, setSelectedResumeState] = useState({
    scopeKey: null,
    id: null,
  });
  const [decisionsState, setDecisionsState] = useState({
    scopeKey: null,
    items: [],
  });

  const jobScopeKey = `${activeOrganizationId ?? "none"}:${jobId ?? "none"}`;
  const sharedResumesLoaded = sharedResumesState.scopeKey === jobScopeKey;
  const sharedResumes = useMemo(
    () => (sharedResumesLoaded ? sharedResumesState.items : []),
    [sharedResumesLoaded, sharedResumesState.items],
  );
  const selectedResumeId =
    selectedResumeState.scopeKey === jobScopeKey ? selectedResumeState.id : null;

  const decisionsByResumeId = useMemo(() => {
    const map = new Map();
    const list = decisionsState.scopeKey === jobScopeKey ? decisionsState.items : [];
    for (const item of list) {
      if (item?.resume_id != null) {
        map.set(item.resume_id, item);
      }
    }
    return map;
  }, [decisionsState, jobScopeKey]);

  const handleDecisionUpdated = useCallback(
    (savedDecision) => {
      if (!savedDecision || savedDecision.resume_id == null) return;
      setDecisionsState((prev) => {
        const existing = prev.scopeKey === jobScopeKey ? prev.items : [];
        const found = existing.some((d) => d.resume_id === savedDecision.resume_id);
        return {
          scopeKey: jobScopeKey,
          items: found
            ? existing.map((d) =>
                d.resume_id === savedDecision.resume_id ? savedDecision : d,
              )
            : [savedDecision, ...existing],
        };
      });
    },
    [jobScopeKey],
  );

  const handleResumesLoaded = useCallback(
    (items) => {
      setSharedResumesState({
        scopeKey: jobScopeKey,
        items: Array.isArray(items) ? items : [],
      });
    },
    [jobScopeKey],
  );

  const handleResumeMutated = useCallback(() => {
    setResumeMutationVersion((version) => version + 1);
  }, []);

  const handleSelectResumeId = useCallback(
    (nextId, meta = null) => {
      setSelectedResumeState({ scopeKey: jobScopeKey, id: nextId });
      setInspectedMetaState({
        scopeKey: jobScopeKey,
        id: nextId,
        screeningResult: meta?.screeningResult ?? null,
        activeWeights: meta?.activeWeights ?? null,
      });
    },
    [jobScopeKey],
  );

  const loading = jobState.key !== fetchKey;
  const job = jobState.key === fetchKey ? jobState.job : null;
  const loadError = jobState.key === fetchKey ? jobState.error : "";
  const notFound = jobState.key === fetchKey ? jobState.notFound : false;

  const normalizedRole = normalizeRoleKey(activeRole ?? activeOrganization?.role) ?? "viewer";
  const tabScopeKey = `${jobScopeKey}:${normalizedRole}`;
  const rawTabParam = searchParams.get("tab");
  const normalizedUrlTab =
    rawTabParam === "overview" || rawTabParam === "resumes" || rawTabParam === "screening"
      ? rawTabParam
      : null;
  const activeWorkspaceTab =
    normalizedUrlTab ??
    (selectedTabState.scopeKey === tabScopeKey
      ? selectedTabState.tab
      : resolveDefaultJobTab(normalizedRole));

  const inspectedMeta =
    inspectedMetaState.scopeKey === jobScopeKey && inspectedMetaState.id === selectedResumeId
      ? inspectedMetaState
      : null;

  function setActiveWorkspaceTab(nextTab) {
    setSelectedTabState({ scopeKey: tabScopeKey, tab: nextTab });
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.set("tab", nextTab);
        return next;
      },
      { replace: true },
    );
  }

  const writable = canWriteJobs(orgContext);
  const deletable = canDeleteJobs(orgContext);

  useEffect(() => {
    const first = consumeOneTimeLocationFlag(location.state, "jobNotice");
    const second = consumeOneTimeLocationFlag(first.nextState, "initialJob");
    if (first.consumed || second.consumed) {
      navigate(`${location.pathname}${location.search}`, {
        replace: true,
        state: second.nextState,
      });
    }
  }, [location.pathname, location.search, location.state, navigate]);

  useEffect(() => {
    if (!activeOrganizationId) return undefined;
    let cancelled = false;

    getJob(jobId)
      .then((data) => {
        if (cancelled) return;
        setJobState({ key: fetchKey, job: data, error: "", notFound: false });
      })
      .catch((error) => {
        if (cancelled) return;
        const parsed = extractApiError(error, "Unable to load this job posting.");
        const isMissing = parsed.status === 404 || error?.message === "Invalid job ID.";
        setJobState({
          key: fetchKey,
          job: null,
          error: parsed.message,
          notFound: isMissing,
        });
      });

    return () => {
      cancelled = true;
    };
  }, [activeOrganizationId, jobId, fetchKey]);

  useEffect(() => {
    if (!activeOrganizationId || !jobId) return undefined;
    let cancelled = false;

    listJobDecisions(jobId)
      .then((items) => {
        if (cancelled) return;
        setDecisionsState({ scopeKey: jobScopeKey, items });
      })
      .catch(() => {
        if (cancelled) return;
        setDecisionsState((prev) =>
          prev.scopeKey === jobScopeKey ? prev : { scopeKey: jobScopeKey, items: [] },
        );
      });

    return () => {
      cancelled = true;
    };
  }, [activeOrganizationId, jobId, jobScopeKey, reloadToken]);

  async function handleToggleArchive() {
    if (!job || !writable || archiving) return;
    setArchiving(true);
    setActionError("");

    const nextArchived = !job.is_archived;

    try {
      const updated = await setJobArchived(job.id, nextArchived);
      setJobState({ key: fetchKey, job: updated, error: "", notFound: false });
      const msg = updated.is_archived
        ? "Job posting archived. You can unarchive it at any time."
        : "Job posting restored to active status.";
      setStatusNotice(msg);
      toast.success(updated.is_archived ? "Job posting archived." : "Job posting unarchived.");
    } catch (error) {
      const parsed = extractApiError(
        error,
        nextArchived
          ? "Unable to archive this job posting."
          : "Unable to unarchive this job posting.",
      );
      setActionError(parsed.message);
    } finally {
      setArchiving(false);
    }
  }

  async function handleConfirmDelete() {
    if (!job || !deletable || deleting) return;
    setDeleting(true);
    setDeleteError("");

    try {
      await deleteJob(job.id, { deleteResumes: true });
      setDeleteDialogOpen(false);
      toast.success(`Job "${job.title}" deleted.`);
      navigate("/jobs", {
        replace: true,
        state: { jobDeletedTitle: job.title },
      });
    } catch (error) {
      const parsed = extractApiError(
        error,
        "Unable to delete this job posting right now.",
      );
      setDeleteError(parsed.message);
    } finally {
      setDeleting(false);
    }
  }

  if (loading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-4 w-36" label="Loading job details" />
        <Skeleton className="h-8 w-80 max-w-full" />
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-8 surface-card rounded-[16px] p-4 sm:p-5 space-y-4">
            <Skeleton className="h-4 w-32" />
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-5/6" />
            <Skeleton className="h-4 w-2/3" />
          </div>
          <div className="lg:col-span-4 surface-card rounded-[16px] p-4 sm:p-5 space-y-4">
            <Skeleton className="h-4 w-28" />
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-3/4" />
          </div>
        </div>
      </div>
    );
  }

  if (notFound) {
    return (
      <div className="space-y-4">
        <Link
          to="/jobs"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-[#595959] hover:text-[#111111] transition-colors"
        >
          <LuArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          Back to job postings
        </Link>
        <EmptyState
          icon={LuBriefcaseBusiness}
          title="Job posting not found"
          description="This job posting does not exist in the selected organization or may have been deleted."
          action={
            <Button as={Link} to="/jobs" variant="secondary" className="rounded-full!">
              Return to job postings
            </Button>
          }
        />
      </div>
    );
  }

  if (loadError || !job) {
    return (
      <div className="space-y-4">
        <Link
          to="/jobs"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-[#595959] hover:text-[#111111] transition-colors"
        >
          <LuArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          Back to job postings
        </Link>
        <GlobalNoticeBanner
          variant="error"
          title="Unable to load job posting"
          message={loadError || "The job posting could not be retrieved."}
          action={
            <Button
              type="button"
              variant="secondary"
              size="sm"
              className="rounded-full!"
              onClick={() => setReloadToken((token) => token + 1)}
            >
              <LuRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Retry
            </Button>
          }
        />
      </div>
    );
  }

  const requiredSkills = Array.isArray(job.required_skills) ? job.required_skills : [];
  const completedResumesCount = sharedResumes.filter((item) => item?.status === "done").length;
  const inFlightResumesCount = sharedResumes.filter(
    (item) => item?.status === "queued" || item?.status === "processing",
  ).length;

  const workspaceTabs = [
    {
      id: "overview",
      label: "Overview & criteria",
      icon: LuFileText,
      count: null,
    },
    {
      id: "resumes",
      label: "Resumes",
      icon: LuUpload,
      count: sharedResumesLoaded ? sharedResumes.length : null,
    },
    {
      id: "screening",
      label: "Screening & ranking",
      icon: LuCpu,
      count: sharedResumesLoaded && completedResumesCount > 0 ? completedResumesCount : null,
    },
  ];

  const scoringWeights = [
    { label: "Skills", pct: "40%", dot: "bg-[#0f172a]" },
    { label: "Experience", pct: "20%", dot: "bg-[#475569]" },
    { label: "Education", pct: "10%", dot: "bg-[#94a3b8]" },
    { label: "Semantic", pct: "30%", dot: "bg-[#059669]" },
  ];

  return (
    <div className="space-y-6">
      <div className="space-y-3">
        <Link
          to="/jobs"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-[#595959] hover:text-[#111111] transition-colors"
        >
          <LuArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          Back to job postings
        </Link>

        {/* Unified Job Hero Header, Criteria Baseline & Section Tabs */}
        <div className="surface-card rounded-[16px] overflow-hidden">
          <div className="px-5 sm:px-6 py-4 sm:py-5 border-b border-[#e6e6e1] flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div className="min-w-0 space-y-1.5">
              <div className="flex flex-wrap items-center gap-2.5">
                <h1 className="text-[20px] sm:text-[24px] font-semibold font-display text-[#111111] tracking-[-0.025em] leading-tight break-words">
                  {job.title}
                </h1>
                <Badge variant={job.is_archived ? "neutral" : "success"} dot>
                  {job.is_archived ? "Archived" : "Active"}
                </Badge>
              </div>
              <p className="text-xs text-[#6b6b6b] tabular-nums flex flex-wrap items-center gap-1.5">
                <span>Position</span>
                <span className="rounded bg-[#f2f2ee] px-1.5 py-0.5 font-mono text-[11px] font-medium text-[#111111]">
                  #{job.id}
                </span>
                <span aria-hidden="true">·</span>
                <span>Created {formatJobDate(job.created_at)}</span>
              </p>
            </div>

            {(writable || deletable) && (
              <div className="flex flex-wrap items-center gap-2 shrink-0">
                {writable && (
                  <Button
                    type="button"
                    variant="primary"
                    size="sm"
                    className="rounded-full! min-h-[34px] px-3.5 text-xs!"
                    onClick={() => setActiveWorkspaceTab("resumes")}
                  >
                    <LuUpload className="h-3.5 w-3.5" aria-hidden="true" />
                    Upload resumes
                  </Button>
                )}
                {writable && (
                  <>
                    <Button
                      as={Link}
                      to={`/jobs/${job.id}/edit`}
                      variant="secondary"
                      size="sm"
                      className="rounded-full! min-h-[34px] px-3.5 text-xs!"
                    >
                      <LuPencil className="h-3.5 w-3.5" aria-hidden="true" />
                      Edit
                    </Button>
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      className="rounded-full! min-h-[34px] px-3.5 text-xs!"
                      loading={archiving}
                      loadingLabel={job.is_archived ? "Unarchiving..." : "Archiving..."}
                      onClick={handleToggleArchive}
                    >
                      {job.is_archived ? (
                        <LuRotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                      ) : (
                        <LuArchive className="h-3.5 w-3.5" aria-hidden="true" />
                      )}
                      {job.is_archived ? "Unarchive" : "Archive"}
                    </Button>
                  </>
                )}
                {deletable && (
                  <Button
                    type="button"
                    variant="danger"
                    size="sm"
                    className="rounded-full! min-h-[34px] px-3.5 text-xs!"
                    title="Permanently delete this job posting and any attached resumes"
                    onClick={() => {
                      setDeleteError("");
                      setDeleteDialogOpen(true);
                    }}
                  >
                    <LuTrash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    Delete
                  </Button>
                )}
              </div>
            )}
          </div>

          <dl className="px-5 py-3 bg-[#fafaf8] border-b border-[#e6e6e1] grid grid-cols-2 sm:grid-cols-4 gap-y-3 gap-x-4 sm:gap-0 sm:divide-x sm:divide-[#e6e6e1] text-xs">
            <div className="sm:px-4 first:sm:pl-0 last:sm:pr-0">
              <dt className="text-[11px] font-medium text-[#6b6b6b] inline-flex items-center gap-1.5">
                <LuClock className="h-3 w-3 text-[#8a8a84] shrink-0" aria-hidden="true" />
                Experience baseline
              </dt>
              <dd className="mt-0.5 font-semibold text-[#111111]">
                {formatExperienceRequirement(job.min_years_experience)}
              </dd>
            </div>
            <div className="sm:px-4 first:sm:pl-0 last:sm:pr-0">
              <dt className="text-[11px] font-medium text-[#6b6b6b] inline-flex items-center gap-1.5">
                <LuGraduationCap className="h-3 w-3 text-[#8a8a84] shrink-0" aria-hidden="true" />
                Education baseline
              </dt>
              <dd className="mt-0.5 font-semibold text-[#111111]">
                {formatJobEducationLabel(job.min_education_level)}
              </dd>
            </div>
            <div className="sm:px-4 first:sm:pl-0 last:sm:pr-0">
              <dt className="text-[11px] font-medium text-[#6b6b6b] inline-flex items-center gap-1.5">
                <LuSparkles className="h-3 w-3 text-[#8a8a84] shrink-0" aria-hidden="true" />
                Required skills
              </dt>
              <dd className="mt-0.5 font-semibold text-[#111111] tabular-nums">
                {requiredSkills.length} {requiredSkills.length === 1 ? "skill" : "skills"}
              </dd>
            </div>
            <div className="sm:px-4 first:sm:pl-0 last:sm:pr-0">
              <dt className="text-[11px] font-medium text-[#6b6b6b] inline-flex items-center gap-1.5">
                <LuCpu className="h-3 w-3 text-[#8a8a84] shrink-0" aria-hidden="true" />
                Scoring model
              </dt>
              <dd className="mt-0.5 font-mono text-[12px] font-medium text-[#111111]">
                hybrid_v2
              </dd>
            </div>
          </dl>

          <div
            role="tablist"
            aria-label="Job workspace sections"
            className="px-4 sm:px-5 bg-surface flex items-center gap-1.5 overflow-x-auto"
          >
            {workspaceTabs.map((tab) => {
              const Icon = tab.icon;
              const selected = activeWorkspaceTab === tab.id;
              return (
                <button
                  key={tab.id}
                  id={`job-workspace-tab-${tab.id}`}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  aria-controls={`job-workspace-panel-${tab.id}`}
                  tabIndex={selected ? 0 : -1}
                  onClick={() => setActiveWorkspaceTab(tab.id)}
                  onKeyDown={(event) =>
                    handleHorizontalTabKeyDown(
                      event,
                      workspaceTabs.map((item) => item.id),
                      tab.id,
                      setActiveWorkspaceTab,
                      "job-workspace-tab-",
                    )
                  }
                  className={`inline-flex items-center gap-2 px-3 py-2.5 text-[13px] border-b-2 transition-colors whitespace-nowrap cursor-pointer ${
                    selected
                      ? "border-brand text-brand font-semibold"
                      : "border-transparent text-ink-muted font-medium hover:text-ink"
                  }`}
                >
                  <Icon
                    className={`h-3.5 w-3.5 shrink-0 ${selected ? "text-brand" : ""}`}
                    aria-hidden="true"
                  />
                  <span>{tab.label}</span>
                  {tab.id === "resumes" && inFlightResumesCount > 0 && (
                    <span
                      className="h-1.5 w-1.5 rounded-full bg-brand animate-pulse"
                      title={`${inFlightResumesCount} resume(s) processing`}
                      aria-hidden="true"
                    />
                  )}
                  {tab.count !== null && (
                    <span
                      className={`tabular-nums rounded-full px-2 py-0.5 text-[11px] font-semibold leading-none ${
                        selected
                          ? "bg-brand text-white"
                          : "bg-surface-subtle text-ink-secondary"
                      }`}
                    >
                      {tab.count}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {statusNotice && (
        <GlobalNoticeBanner
          variant="success"
          message={statusNotice}
          onDismiss={() => setStatusNotice("")}
        />
      )}

      {actionError && (
        <GlobalNoticeBanner
          variant="error"
          title="Action failed"
          message={actionError}
          onDismiss={() => setActionError("")}
        />
      )}

      {/* Tab 1: Overview & Criteria */}
      <div
        id="job-workspace-panel-overview"
        role="tabpanel"
        aria-labelledby="job-workspace-tab-overview"
        className={activeWorkspaceTab === "overview" ? "space-y-4" : "hidden"}
      >
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
          <div className="lg:col-span-8 space-y-4 min-w-0">
            <section
              className="surface-card rounded-[16px] p-4 sm:p-5 space-y-2.5"
              aria-labelledby="job-description-heading"
            >
              <h2
                id="job-description-heading"
                className="text-[13.5px] font-semibold text-[#111111] tracking-[-0.01em]"
              >
                Job description
              </h2>
              <p className="text-[13.5px] text-[#3d3d3a] whitespace-pre-wrap break-words leading-[1.65]">
                {job.description}
              </p>
            </section>

            <section
              className="surface-card rounded-[16px] p-4 sm:p-5 space-y-3"
              aria-labelledby="job-skills-heading"
            >
              <div className="flex items-center justify-between gap-2">
                <h2
                  id="job-skills-heading"
                  className="text-[13.5px] font-semibold text-[#111111] tracking-[-0.01em]"
                >
                  Required skills
                </h2>
                <span className="rounded-full border border-[#e6e6e1] bg-[#fafaf8] px-2.5 py-0.5 text-[11px] font-medium text-[#595959] tabular-nums">
                  {requiredSkills.length} {requiredSkills.length === 1 ? "skill" : "skills"}
                </span>
              </div>

              {requiredSkills.length === 0 ? (
                <p className="text-sm text-[#6b6b6b]">
                  No specific required skills have been listed for this role.
                </p>
              ) : (
                <ul className="flex flex-wrap gap-2">
                  {requiredSkills.map((skill) => (
                    <li key={skill} className="max-w-full">
                      <span className="inline-flex items-center rounded-full border border-[#e2e2dc] bg-[#fafaf8] px-3 py-1 text-xs font-medium text-[#111111] leading-snug break-words">
                        {skill}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>

          <aside className="lg:col-span-4 space-y-4">
            <div
              className="surface-card rounded-[16px] p-4 sm:p-5 space-y-3.5"
              aria-labelledby="job-readiness-heading"
            >
              <div className="flex items-center justify-between gap-2">
                <h2
                  id="job-readiness-heading"
                  className="text-[13.5px] font-semibold text-[#111111] tracking-[-0.01em]"
                >
                  Pipeline
                </h2>
                {sharedResumesLoaded && inFlightResumesCount > 0 ? (
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface-subtle px-2.5 py-0.5 text-[11px] font-medium text-ink-secondary tabular-nums">
                    <span className="h-1.5 w-1.5 rounded-full bg-brand animate-pulse" aria-hidden="true" />
                    {inFlightResumesCount} processing
                  </span>
                ) : sharedResumesLoaded && completedResumesCount > 0 ? (
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-success-border bg-success-bg px-2.5 py-0.5 text-[11px] font-medium text-success-text">
                    <span className="h-1.5 w-1.5 rounded-full bg-[#059669]" aria-hidden="true" />
                    Ready
                  </span>
                ) : (
                  <span className="font-mono text-[11px] text-[#6b6b6b]">hybrid_v2</span>
                )}
              </div>

              <dl className="grid grid-cols-2 gap-2.5">
                <div className="rounded-[12px] border border-[#e6e6e1] bg-[#fafaf8] px-3 py-2.5">
                  <dt className="text-[11px] font-medium text-[#6b6b6b]">Uploaded</dt>
                  <dd className="mt-0.5 text-xl font-semibold font-display text-[#111111] tabular-nums">
                    {sharedResumesLoaded ? sharedResumes.length : "—"}
                  </dd>
                </div>
                <div className="rounded-[12px] border border-[#e6e6e1] bg-[#fafaf8] px-3 py-2.5">
                  <dt className="text-[11px] font-medium text-[#6b6b6b]">Ready to score</dt>
                  <dd className="mt-0.5 text-xl font-semibold font-display text-[#111111] tabular-nums">
                    {sharedResumesLoaded ? completedResumesCount : "—"}
                  </dd>
                </div>
              </dl>

              <div className="pt-3 border-t border-[#ecece7] space-y-2">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="font-medium text-[#6b6b6b]">Scoring weights</span>
                  <span className="font-mono text-[#595959]">hybrid_v2</span>
                </div>
                <div
                  className="h-1.5 w-full rounded-full bg-surface-subtle overflow-hidden flex gap-0.5"
                  aria-hidden="true"
                >
                  <div className="h-full bg-[#0f172a]" style={{ width: "40%" }} />
                  <div className="h-full bg-[#475569]" style={{ width: "20%" }} />
                  <div className="h-full bg-[#94a3b8]" style={{ width: "10%" }} />
                  <div className="h-full bg-[#059669]" style={{ width: "30%" }} />
                </div>
                <div className="grid grid-cols-2 gap-x-3 gap-y-1 text-[11px] text-[#595959]">
                  {scoringWeights.map((weight) => (
                    <div key={weight.label} className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5">
                        <span className={`h-1.5 w-1.5 rounded-full shrink-0 ${weight.dot}`} aria-hidden="true" />
                        <span>{weight.label}</span>
                      </span>
                      <span className="font-medium text-[#111111] tabular-nums">{weight.pct}</span>
                    </div>
                  ))}
                </div>
              </div>

              <div className="pt-0.5 flex flex-col gap-2">
                <button
                  type="button"
                  onClick={() => setActiveWorkspaceTab("screening")}
                  className="w-full inline-flex items-center justify-between rounded-full bg-[#0f172a] hover:bg-[#1e293b] px-4 py-2 text-xs font-semibold text-white transition-colors cursor-pointer shadow-[0_6px_16px_-4px_rgba(15,23,42,0.28)]"
                >
                  <span>Open screening</span>
                  <LuArrowRight className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  onClick={() => setActiveWorkspaceTab("resumes")}
                  className="w-full inline-flex items-center justify-between rounded-full border border-line-strong bg-surface-subtle hover:bg-surface-hover px-4 py-2 text-xs font-medium text-ink transition-colors cursor-pointer"
                >
                  <span>Manage resumes</span>
                  <LuArrowRight className="h-3.5 w-3.5 text-[#6b6b6b] shrink-0" aria-hidden="true" />
                </button>
              </div>
            </div>
          </aside>
        </div>
      </div>

      {/* Tab 2: Resumes (Drawers remain outside hidden tabpanel inside JobResumesSection) */}
      <JobResumesSection
        key={`resumes:${activeOrganizationId ?? "none"}:${job.id}`}
        jobId={job.id}
        orgContext={orgContext}
        hidden={activeWorkspaceTab !== "resumes"}
        selectedResumeId={selectedResumeId}
        selectedScreeningResult={inspectedMeta?.screeningResult ?? null}
        selectedScreeningWeights={inspectedMeta?.activeWeights ?? null}
        decisionsByResumeId={decisionsByResumeId}
        onDecisionUpdated={handleDecisionUpdated}
        onSelectResumeId={handleSelectResumeId}
        onResumesLoaded={handleResumesLoaded}
        onResumeMutated={handleResumeMutated}
      />

      {/* Tab 3: Screening & Ranking */}
      <div
        id="job-workspace-panel-screening"
        role="tabpanel"
        aria-labelledby="job-workspace-tab-screening"
        className={activeWorkspaceTab === "screening" ? "block" : "hidden"}
      >
        <JobScreeningSection
          key={`screening:${activeOrganizationId ?? "none"}:${job.id}`}
          job={job}
          resumes={sharedResumes}
          resumesLoaded={sharedResumesLoaded}
          mutationVersion={resumeMutationVersion}
          orgContext={orgContext}
          decisionsByResumeId={decisionsByResumeId}
          inspectedResumeId={selectedResumeId}
          isActive={activeWorkspaceTab === "screening"}
          onDecisionUpdated={handleDecisionUpdated}
          onInspectResume={handleSelectResumeId}
        />
      </div>

      <ConfirmDialog
        open={deleteDialogOpen}
        title={`Delete "${job.title}" permanently?`}
        description={
          sharedResumes.length > 0
            ? `This action permanently removes the job posting and all ${sharedResumes.length} attached ${sharedResumes.length === 1 ? "resume" : "resumes"} (including extracted text, parsed skills, and queued uploads). This action cannot be undone.`
            : "This action permanently removes the job posting and any attached resumes or queued uploads. This action cannot be undone."
        }
        confirmLabel={sharedResumes.length > 0 ? "Delete job & all resumes" : "Delete permanently"}
        confirmLoadingLabel="Deleting..."
        cancelLabel="Cancel"
        variant="danger"
        loading={deleting}
        error={deleteError}
        onConfirm={handleConfirmDelete}
        onCancel={() => {
          if (!deleting) {
            setDeleteDialogOpen(false);
            setDeleteError("");
          }
        }}
      />
    </div>
  );
}
