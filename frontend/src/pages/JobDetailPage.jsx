import { useCallback, useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import {
  FiArchive,
  FiArrowLeft,
  FiBriefcase,
  FiCpu,
  FiEdit2,
  FiFileText,
  FiRefreshCw,
  FiRotateCcw,
  FiTrash2,
  FiUploadCloud,
} from "react-icons/fi";
import { extractApiError } from "../api/errorMessage.js";
import { deleteJob, getJob, setJobArchived } from "../api/jobsApi.js";
import GlobalNoticeBanner from "../components/feedback/GlobalNoticeBanner.jsx";
import JobResumesSection from "../components/resumes/JobResumesSection.jsx";
import JobScreeningSection from "../components/screening/JobScreeningSection.jsx";
import Badge from "../components/ui/Badge.jsx";
import Button from "../components/ui/Button.jsx";
import ConfirmDialog from "../components/ui/ConfirmDialog.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import RoleBadge from "../components/ui/RoleBadge.jsx";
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

  const [reloadToken, setReloadToken] = useState(0);
  const fetchKey = `${activeOrganizationId ?? "none"}:${jobId ?? "none"}:${reloadToken}`;
  const [jobState, setJobState] = useState({
    key: null,
    job: null,
    error: "",
    notFound: false,
  });

  const [statusNotice, setStatusNotice] = useState(() =>
    typeof location.state?.jobNotice === "string" ? location.state.jobNotice : "",
  );
  const [actionError, setActionError] = useState("");
  const [archiving, setArchiving] = useState(false);

  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");
  const [selectedTabState, setSelectedTabState] = useState({
    scopeKey: null,
    tab: null,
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

  const jobScopeKey = `${activeOrganizationId ?? "none"}:${jobId ?? "none"}`;
  const sharedResumesLoaded = sharedResumesState.scopeKey === jobScopeKey;
  const sharedResumes = sharedResumesLoaded ? sharedResumesState.items : [];
  const selectedResumeId =
    selectedResumeState.scopeKey === jobScopeKey ? selectedResumeState.id : null;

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
    (nextId) => {
      setSelectedResumeState({ scopeKey: jobScopeKey, id: nextId });
    },
    [jobScopeKey],
  );

  const loading = jobState.key !== fetchKey;
  const job = jobState.key === fetchKey ? jobState.job : null;
  const loadError = jobState.key === fetchKey ? jobState.error : "";
  const notFound = jobState.key === fetchKey ? jobState.notFound : false;

  const normalizedRole = normalizeRoleKey(activeRole ?? activeOrganization?.role) ?? "viewer";
  const tabScopeKey = `${jobScopeKey}:${normalizedRole}`;
  const activeWorkspaceTab =
    selectedTabState.scopeKey === tabScopeKey
      ? selectedTabState.tab
      : resolveDefaultJobTab(normalizedRole);

  function setActiveWorkspaceTab(nextTab) {
    setSelectedTabState({ scopeKey: tabScopeKey, tab: nextTab });
  }

  const writable = canWriteJobs(orgContext);
  const deletable = canDeleteJobs(orgContext);

  useEffect(() => {
    const { consumed, nextState } = consumeOneTimeLocationFlag(
      location.state,
      "jobNotice",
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

  async function handleToggleArchive() {
    if (!job || !writable || archiving) return;
    setArchiving(true);
    setActionError("");

    const nextArchived = !job.is_archived;

    try {
      const updated = await setJobArchived(job.id, nextArchived);
      setJobState({ key: fetchKey, job: updated, error: "", notFound: false });
      setStatusNotice(
        updated.is_archived
          ? "Job posting archived. You can unarchive it at any time."
          : "Job posting restored to active status.",
      );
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
      await deleteJob(job.id);
      setDeleteDialogOpen(false);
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
      <div className="space-y-6">
        <Skeleton className="h-4 w-36" label="Loading job details" />
        <Skeleton className="h-8 w-80 max-w-full" />
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <div className="lg:col-span-2 surface-card p-6 space-y-4">
            <Skeleton className="h-4 w-32" />
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-5/6" />
            <Skeleton className="h-4 w-2/3" />
          </div>
          <div className="surface-card p-6 space-y-4">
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
      <div className="space-y-6">
        <Link
          to="/jobs"
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-ink-secondary hover:text-ink transition-colors min-h-9"
        >
          <FiArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          Back to job postings
        </Link>
        <EmptyState
          icon={FiBriefcase}
          title="Job posting not found"
          description="This job posting does not exist in the selected organization or may have been deleted."
          action={
            <Button as={Link} to="/jobs" variant="secondary">
              Return to job postings
            </Button>
          }
        />
      </div>
    );
  }

  if (loadError || !job) {
    return (
      <div className="space-y-6">
        <Link
          to="/jobs"
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-ink-secondary hover:text-ink transition-colors min-h-9"
        >
          <FiArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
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
              onClick={() => setReloadToken((token) => token + 1)}
            >
              <FiRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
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
      icon: FiFileText,
      count: null,
    },
    {
      id: "resumes",
      label: "Resumes",
      icon: FiUploadCloud,
      count: sharedResumesLoaded ? sharedResumes.length : null,
    },
    {
      id: "screening",
      label: "Screening & ranking",
      icon: FiCpu,
      count: sharedResumesLoaded && completedResumesCount > 0 ? completedResumesCount : null,
    },
  ];

  return (
    <div className="space-y-6">
      <div className="space-y-3">
        <Link
          to="/jobs"
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-ink-secondary hover:text-ink transition-colors min-h-8"
        >
          <FiArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          Back to job postings
        </Link>

        {/* Unified Job Hero Header, Criteria Baseline & Section Tabs */}
        <div className="surface-card overflow-hidden">
          <div className="p-5 sm:p-6 border-b border-line flex flex-col sm:flex-row sm:items-start justify-between gap-4">
            <div className="min-w-0 space-y-1.5">
              <div className="flex flex-wrap items-center gap-2.5">
                <h1 className="text-xl sm:text-2xl font-bold text-ink tracking-tight break-words">
                  {job.title}
                </h1>
                <Badge variant={job.is_archived ? "neutral" : "success"} dot>
                  {job.is_archived ? "Archived" : "Active"}
                </Badge>
                <RoleBadge role={normalizedRole} size="xs" />
              </div>
              <p className="text-xs text-ink-muted tabular-nums">
                Position <span className="font-mono text-ink-secondary">#{job.id}</span> · Created{" "}
                {formatJobDate(job.created_at)}
              </p>
            </div>

            {(writable || deletable) && (
              <div className="flex flex-wrap items-center gap-2 shrink-0">
                {writable && normalizedRole === "recruiter" && (
                  <Button
                    type="button"
                    variant="primary"
                    size="sm"
                    onClick={() => setActiveWorkspaceTab("resumes")}
                  >
                    <FiUploadCloud className="h-3.5 w-3.5" aria-hidden="true" />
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
                    >
                      <FiEdit2 className="h-3.5 w-3.5" aria-hidden="true" />
                      Edit
                    </Button>
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      loading={archiving}
                      loadingLabel={job.is_archived ? "Unarchiving..." : "Archiving..."}
                      onClick={handleToggleArchive}
                    >
                      {job.is_archived ? (
                        <FiRotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                      ) : (
                        <FiArchive className="h-3.5 w-3.5" aria-hidden="true" />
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
                    title="Jobs can be deleted only when 0 resumes are attached and no batches are processing"
                    onClick={() => {
                      setDeleteError("");
                      setDeleteDialogOpen(true);
                    }}
                  >
                    <FiTrash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    Delete
                  </Button>
                )}
              </div>
            )}
          </div>

          <dl className="px-5 py-3.5 bg-surface-subtle/45 border-b border-line grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            <div>
              <dt className="text-[11px] font-semibold text-ink-muted">Experience baseline</dt>
              <dd className="mt-0.5 font-semibold text-ink">
                {formatExperienceRequirement(job.min_years_experience)}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] font-semibold text-ink-muted">Education baseline</dt>
              <dd className="mt-0.5 font-semibold text-ink">
                {formatJobEducationLabel(job.min_education_level)}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] font-semibold text-ink-muted">Required skills</dt>
              <dd className="mt-0.5 font-semibold text-ink tabular-nums">
                {requiredSkills.length} {requiredSkills.length === 1 ? "skill" : "skills"}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] font-semibold text-ink-muted">Scoring model</dt>
              <dd className="mt-0.5 font-mono text-ink-secondary">
                hybrid_v2
              </dd>
            </div>
          </dl>

          <div
            role="tablist"
            aria-label="Job workspace sections"
            className="px-4 sm:px-5 bg-surface flex items-center gap-1 overflow-x-auto"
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
                  className={`inline-flex items-center gap-2 px-3.5 py-3 text-xs sm:text-sm font-semibold border-b-2 transition-colors whitespace-nowrap ${
                    selected
                      ? "border-brand text-brand"
                      : "border-transparent text-ink-secondary hover:text-ink"
                  }`}
                >
                  <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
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
                      className={`tabular-nums rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                        selected
                          ? "bg-brand-soft text-brand"
                          : "bg-surface-subtle text-ink-muted"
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
        className={activeWorkspaceTab === "overview" ? "space-y-6" : "hidden"}
      >
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 items-start">
          <div className="lg:col-span-2 space-y-6 min-w-0">
            <section
              className="surface-card p-5 sm:p-6 space-y-3"
              aria-labelledby="job-description-heading"
            >
              <h2 id="job-description-heading" className="text-sm font-semibold text-ink">
                Job description
              </h2>
              <p className="text-sm text-ink-secondary whitespace-pre-wrap break-words leading-relaxed">
                {job.description}
              </p>
            </section>

            <section
              className="surface-card p-5 sm:p-6 space-y-3"
              aria-labelledby="job-skills-heading"
            >
              <div className="flex items-center justify-between gap-2">
                <h2 id="job-skills-heading" className="text-sm font-semibold text-ink">
                  Required skills
                </h2>
                <span className="text-xs text-ink-muted tabular-nums">
                  {requiredSkills.length} {requiredSkills.length === 1 ? "skill" : "skills"}
                </span>
              </div>

              {requiredSkills.length === 0 ? (
                <p className="text-sm text-ink-muted">
                  No specific required skills have been listed for this role.
                </p>
              ) : (
                <ul className="flex flex-wrap gap-2">
                  {requiredSkills.map((skill) => (
                    <li key={skill} className="max-w-full">
                      <Badge variant="brand" className="max-w-full whitespace-normal break-words">
                        {skill}
                      </Badge>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>

          <aside className="space-y-4">
            <div
              className="surface-card rounded-[20px] p-5 space-y-4"
              aria-labelledby="job-readiness-heading"
            >
              <div className="flex items-center justify-between gap-2">
                <h2 id="job-readiness-heading" className="text-sm font-semibold text-ink">
                  Pipeline
                </h2>
                <span className="font-mono text-[11px] text-ink-muted">hybrid_v2</span>
              </div>

              {sharedResumesLoaded && (
                <dl className="grid grid-cols-2 gap-2.5 text-xs">
                  <div className="rounded-xl bg-surface-subtle/75 px-3 py-2.5">
                    <dt className="text-[11px] font-semibold text-ink-muted">Resumes</dt>
                    <dd className="mt-1 text-lg font-bold font-display text-ink tabular-nums">
                      {sharedResumes.length}
                    </dd>
                  </div>
                  <div className="rounded-xl bg-brand-soft/65 px-3 py-2.5">
                    <dt className="text-[11px] font-semibold text-brand">Ready</dt>
                    <dd className="mt-1 text-lg font-bold font-display text-brand tabular-nums">
                      {completedResumesCount}
                    </dd>
                  </div>
                </dl>
              )}

              <div className="flex flex-col gap-2">
                <Button
                  type="button"
                  variant="primary"
                  size="sm"
                  onClick={() => setActiveWorkspaceTab("screening")}
                  className="w-full justify-between"
                >
                  <span className="inline-flex items-center gap-2">
                    <FiCpu className="h-4 w-4" aria-hidden="true" />
                    Screening &amp; ranking
                  </span>
                  {sharedResumesLoaded && (
                    <span className="text-[11px] font-semibold text-white/90 tabular-nums">
                      {completedResumesCount}
                    </span>
                  )}
                </Button>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => setActiveWorkspaceTab("resumes")}
                  className="w-full justify-between"
                >
                  <span className="inline-flex items-center gap-2">
                    <FiUploadCloud className="h-4 w-4 text-brand" aria-hidden="true" />
                    Resumes
                  </span>
                  {sharedResumesLoaded && (
                    <span className="text-[11px] font-semibold text-ink-muted tabular-nums">
                      {sharedResumes.length}
                    </span>
                  )}
                </Button>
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
          onInspectResume={handleSelectResumeId}
        />
      </div>

      <ConfirmDialog
        open={deleteDialogOpen}
        title={`Delete "${job.title}" permanently?`}
        description="This action permanently removes the job posting and cannot be undone. Jobs with attached resumes or active resume processing cannot be deleted until those items are cleared."
        confirmLabel="Delete permanently"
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
