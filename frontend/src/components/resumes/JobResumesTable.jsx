import { useMemo, useState } from "react";
import {
  FiAlertTriangle,
  FiCheckCircle,
  FiEye,
  FiFileText,
  FiLoader,
  FiRefreshCw,
  FiSearch,
  FiTrash2,
  FiX,
} from "react-icons/fi";
import { formatJobDate } from "../../utils/jobDomain.js";
import {
  getResumeActionPermissions,
  getResumeStatusMeta,
  hasParseWarnings,
  parseResumeDataSafe,
} from "../../utils/resumeDomain.js";
import { canWriteJobs } from "../../utils/rolePermissions.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Badge from "../ui/Badge.jsx";
import Button from "../ui/Button.jsx";
import EmptyState from "../ui/EmptyState.jsx";
import Skeleton from "../ui/Skeleton.jsx";

function CandidateCell({ resume, parsed }) {
  if (parsed.name) {
    return <span className="text-sm font-medium text-ink break-words">{parsed.name}</span>;
  }
  if (resume.status === "processing") {
    return (
      <span className="inline-flex items-center gap-1.5 text-xs text-warning-text font-medium">
        <span className="h-1.5 w-1.5 rounded-full bg-warning-text animate-pulse" aria-hidden="true" />
        Extracting...
      </span>
    );
  }
  if (resume.status === "queued") {
    return (
      <span className="inline-flex items-center gap-1.5 text-xs text-info-text font-medium">
        <span className="h-1.5 w-1.5 rounded-full bg-info-text animate-pulse" aria-hidden="true" />
        Queued...
      </span>
    );
  }
  if (resume.status === "failed") {
    return <span className="text-xs text-ink-muted">Unavailable</span>;
  }
  return <span className="text-xs text-ink-muted">Name not extracted</span>;
}

function SkillsCell({ resume, parsed }) {
  if (resume.status === "queued" || resume.status === "processing") {
    return (
      <span className="inline-flex items-center">
        <span
          className="inline-block h-4 w-16 rounded-full bg-surface-subtle animate-pulse"
          aria-hidden="true"
        />
        <span className="sr-only">Extracting skills</span>
      </span>
    );
  }
  if (resume.status !== "done") {
    return <span className="text-xs text-ink-muted">—</span>;
  }

  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <span className="text-xs text-ink-secondary tabular-nums">
        {parsed.skills.length} {parsed.skills.length === 1 ? "skill" : "skills"}
      </span>
      {parsed.skills_reviewed && (
        <Badge variant="success" icon={FiCheckCircle}>
          Reviewed
        </Badge>
      )}
    </div>
  );
}

export default function JobResumesTable({
  resumes = [],
  loading = false,
  refreshing = false,
  deletingResumeId = null,
  deletingAll = false,
  liveSyncActive = false,
  liveSyncError = "",
  liveSyncPaused = false,
  error = "",
  statusAnnouncement = "",
  orgContext,
  onRefresh,
  onInspect,
  onRequestDelete,
  onRequestDeleteAll,
}) {
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const canDeleteAll = canWriteJobs(orgContext);
  const statusCounts = resumes.reduce(
    (acc, item) => {
      if (item?.status in acc) acc[item.status] += 1;
      return acc;
    },
    { queued: 0, processing: 0, done: 0, failed: 0 },
  );
  const needsReviewCount = resumes.reduce(
    (acc, item) =>
      acc + (hasParseWarnings(item, parseResumeDataSafe(item?.parsed_data)) ? 1 : 0),
    0,
  );

  const inFlightCount = statusCounts.queued + statusCounts.processing;
  const settledCount = statusCounts.done + statusCounts.failed;
  const hasInFlight = inFlightCount > 0;
  const settledPercent =
    resumes.length > 0 && settledCount > 0
      ? Math.min(100, Math.round((settledCount / resumes.length) * 100))
      : 0;

  const filteredResumes = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    return resumes.filter((resume) => {
      if (statusFilter === "done" && resume.status !== "done") return false;
      if (statusFilter === "processing" && resume.status !== "processing" && resume.status !== "queued") {
        return false;
      }
      if (statusFilter === "failed" && resume.status !== "failed") return false;
      if (!query) return true;

      const parsed = parseResumeDataSafe(resume.parsed_data);
      const haystack = [
        resume.filename,
        parsed.name,
        parsed.email,
        ...(Array.isArray(parsed.skills) ? parsed.skills : []),
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return haystack.includes(query);
    });
  }, [resumes, searchQuery, statusFilter]);

  const hasActiveFilter = Boolean(searchQuery.trim()) || statusFilter !== "all";

  return (
    <div className="surface-card overflow-hidden">
      <div className="px-5 py-4 border-b border-line flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="space-y-1 min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold text-ink">Uploaded resumes</h3>
            {!loading && !error && (
              <span className="text-xs font-medium text-ink-muted tabular-nums">
                · {resumes.length} {resumes.length === 1 ? "resume" : "resumes"}
              </span>
            )}
            {hasInFlight && liveSyncActive && !loading && !error && (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-brand-border bg-brand-soft px-2 py-0.5 text-[11px] font-semibold text-brand">
                <span className="h-1.5 w-1.5 rounded-full bg-brand animate-pulse" aria-hidden="true" />
                Live
              </span>
            )}
          </div>
          {!loading && !error && resumes.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              {statusCounts.done > 0 && (
                <Badge variant="success" dot className="tabular-nums">
                  Completed: {statusCounts.done}
                </Badge>
              )}
              {needsReviewCount > 0 && (
                <Badge variant="warning" dot className="tabular-nums">
                  Needs review: {needsReviewCount}
                </Badge>
              )}
              {statusCounts.queued > 0 && (
                <Badge variant="info" dot className="tabular-nums">
                  Queued: {statusCounts.queued}
                </Badge>
              )}
              {statusCounts.processing > 0 && (
                <Badge variant="warning" dot className="tabular-nums">
                  Processing: {statusCounts.processing}
                </Badge>
              )}
              {statusCounts.failed > 0 && (
                <Badge variant="danger" dot className="tabular-nums">
                  Failed: {statusCounts.failed}
                </Badge>
              )}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2 self-start sm:self-center shrink-0">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            loading={refreshing}
            loadingLabel="Refreshing..."
            disabled={loading || deletingAll}
            onClick={onRefresh}
          >
            <FiRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Refresh
          </Button>
          {canDeleteAll && !loading && !error && resumes.length > 0 && onRequestDeleteAll && (
            <Button
              type="button"
              variant="danger"
              size="sm"
              loading={deletingAll}
              loadingLabel="Deleting all..."
              disabled={loading || Boolean(deletingResumeId)}
              onClick={onRequestDeleteAll}
            >
              <FiTrash2 className="h-3.5 w-3.5" aria-hidden="true" />
              Delete all
            </Button>
          )}
        </div>
      </div>

      <span role="status" aria-live="polite" className="sr-only">
        {statusAnnouncement}
      </span>

      {hasInFlight && !loading && !error && (
        liveSyncPaused ? (
          <div className="px-5 py-2.5 bg-warning-bg border-b border-warning-border text-xs text-warning-text flex items-center justify-between gap-3">
            <span>
              {liveSyncError || "Connection interrupted."} Live updates paused — click Refresh to resume.
            </span>
          </div>
        ) : (
          <div
            className="px-5 py-2.5 bg-info-bg/60 border-b border-info-border space-y-2"
            role="status"
            aria-live="polite"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-info-text">
              <span className="inline-flex items-center gap-2 font-medium">
                <FiLoader className="h-3.5 w-3.5 animate-spin shrink-0" aria-hidden="true" />
                Extracting {inFlightCount} {inFlightCount === 1 ? "resume" : "resumes"} in real time...
              </span>
              {settledCount > 0 && (
                <span className="tabular-nums font-semibold">
                  {settledCount} / {resumes.length} ({settledPercent}%)
                </span>
              )}
            </div>
            <div className="h-1.5 w-full rounded-full bg-surface overflow-hidden border border-info-border/60">
              {settledPercent > 0 ? (
                <div
                  className="h-full bg-brand-accent transition-[width] duration-300 ease-[var(--ease-out)]"
                  style={{ width: `${settledPercent}%` }}
                />
              ) : (
                <div className="h-full bg-brand-accent srs-progress-indeterminate" />
              )}
            </div>
          </div>
        )
      )}

      {!loading && !error && resumes.length > 0 && (
        <div className="px-5 py-3 border-b border-line bg-surface-subtle/35 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
          <div className="relative flex-1 max-w-sm">
            <FiSearch
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-ink-muted"
              aria-hidden="true"
            />
            <input
              type="search"
              value={searchQuery}
              onChange={(event) => setSearchQuery(event.target.value)}
              placeholder="Search filename, candidate, or skill..."
              aria-label="Filter uploaded resumes"
              className="w-full min-h-8.5 rounded-lg border border-line bg-surface pl-8 pr-8 py-1.5 text-xs text-ink placeholder:text-ink-muted focus:border-brand focus:outline-none"
            />
            {searchQuery && (
              <button
                type="button"
                onClick={() => setSearchQuery("")}
                aria-label="Clear resume search"
                className="absolute right-2 top-1/2 -translate-y-1/2 text-ink-muted hover:text-ink p-1"
              >
                <FiX className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter by status">
            {[
              { value: "all", label: `All (${resumes.length})` },
              { value: "done", label: `Done (${statusCounts.done})` },
              { value: "processing", label: `Processing (${inFlightCount})` },
              { value: "failed", label: `Failed (${statusCounts.failed})` },
            ].map((pill) => {
              const active = statusFilter === pill.value;
              return (
                <button
                  key={pill.value}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setStatusFilter(pill.value)}
                  className={`rounded-full border px-2.5 py-1 text-xs font-medium transition-colors tabular-nums ${
                    active
                      ? "border-ink bg-ink text-white"
                      : "border-line bg-surface text-ink-secondary hover:bg-surface-hover"
                  }`}
                >
                  {pill.label}
                </button>
              );
            })}
          </div>
        </div>
      )}

      {error ? (
        <div className="p-5">
          <GlobalNoticeBanner
            variant="error"
            title="Unable to load resumes"
            message={error}
            action={
              <Button type="button" variant="secondary" size="sm" onClick={onRefresh}>
                <FiRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                Retry
              </Button>
            }
          />
        </div>
      ) : loading ? (
        <div className="divide-y divide-line">
          {[0, 1, 2].map((row) => (
            <div
              key={row}
              className="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
            >
              <div className="space-y-2 flex-1">
                <Skeleton className="h-4 w-52" label={row === 0 ? "Loading job resumes" : undefined} />
                <Skeleton className="h-3.5 w-36" />
              </div>
              <Skeleton className="h-7 w-24" />
            </div>
          ))}
        </div>
      ) : resumes.length === 0 ? (
        <EmptyState
          icon={FiFileText}
          rivePreset="empty-resumes"
          title="No resumes uploaded yet"
          description="Uploaded PDF and DOCX resumes appear here."
          className="border-0 shadow-none rounded-none"
        />
      ) : filteredResumes.length === 0 && hasActiveFilter ? (
        <EmptyState
          icon={FiSearch}
          title="No resumes match your filters"
          description="Try a different search query or reset the status filter."
          action={
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => {
                setSearchQuery("");
                setStatusFilter("all");
              }}
            >
              Clear filters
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
                  <th scope="col" className="w-[30%]">Filename</th>
                  <th scope="col" className="w-[20%]">Candidate</th>
                  <th scope="col" className="w-[14%]">Status</th>
                  <th scope="col" className="w-[16%]">Skills</th>
                  <th scope="col" className="w-[10%] whitespace-nowrap">Uploaded</th>
                  <th scope="col" className="w-[10%] text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredResumes.map((resume) => {
                  const parsed = parseResumeDataSafe(resume.parsed_data);
                  const statusMeta = getResumeStatusMeta(resume.status);
                  const needsReview = hasParseWarnings(resume, parsed);
                  const permissions = getResumeActionPermissions(resume, orgContext);
                  const inFlight = resume.status === "queued" || resume.status === "processing";
                  const isDeleting = deletingResumeId === resume.id;

                  return (
                    <tr
                      key={resume.id}
                      className={`hover:bg-surface-hover transition-colors align-top ${
                        isDeleting
                          ? "opacity-60"
                          : inFlight
                            ? "bg-surface-subtle/35"
                            : ""
                      }`}
                    >
                      <td>
                        <div className="min-w-0 space-y-1">
                          <button
                            type="button"
                            onClick={() => onInspect(resume)}
                            className="text-left font-semibold text-ink hover:text-brand transition-colors break-words"
                          >
                            {resume.filename}
                          </button>
                          {resume.status === "failed" && resume.failure_reason && (
                            <p className="text-xs text-danger-text leading-snug break-words">
                              {resume.failure_reason}
                            </p>
                          )}
                        </div>
                      </td>
                      <td>
                        <CandidateCell resume={resume} parsed={parsed} />
                      </td>
                      <td>
                        {isDeleting ? (
                          <Badge variant="danger" icon={FiLoader} iconClassName="animate-spin">
                            Deleting...
                          </Badge>
                        ) : inFlight ? (
                          <Badge variant={statusMeta.variant} icon={FiLoader} iconClassName="animate-spin">
                            {statusMeta.label}
                          </Badge>
                        ) : (
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge variant={statusMeta.variant} dot>
                              {statusMeta.label}
                            </Badge>
                            {needsReview && (
                              <Badge variant="warning" icon={FiAlertTriangle}>
                                Needs review
                              </Badge>
                            )}
                          </div>
                        )}
                      </td>
                      <td>
                        <SkillsCell resume={resume} parsed={parsed} />
                      </td>
                      <td className="whitespace-nowrap text-xs text-ink-muted tabular-nums">
                        {formatJobDate(resume.uploaded_at)}
                      </td>
                      <td className="text-right whitespace-nowrap">
                        <div className="inline-flex items-center justify-end gap-1">
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            onClick={() => onInspect(resume)}
                            aria-label={`Inspect ${resume.filename}`}
                          >
                            <FiEye className="h-3.5 w-3.5" aria-hidden="true" />
                            Details
                          </Button>
                          {permissions.canDelete && (
                            <Button
                              type="button"
                              variant="ghost"
                              size="sm"
                              onClick={() => onRequestDelete(resume)}
                              aria-label={`Delete ${resume.filename}`}
                              className="text-danger-text hover:text-danger-text hover:bg-danger-bg"
                            >
                              <FiTrash2 className="h-3.5 w-3.5" aria-hidden="true" />
                            </Button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Mobile stacked card view */}
          <ul className="md:hidden divide-y divide-line">
            {filteredResumes.map((resume) => {
              const parsed = parseResumeDataSafe(resume.parsed_data);
              const statusMeta = getResumeStatusMeta(resume.status);
              const needsReview = hasParseWarnings(resume, parsed);
              const permissions = getResumeActionPermissions(resume, orgContext);
              const inFlight = resume.status === "queued" || resume.status === "processing";
              const isDeleting = deletingResumeId === resume.id;

              return (
                <li
                  key={resume.id}
                  className={`p-4 space-y-3 ${
                    isDeleting ? "opacity-60" : inFlight ? "bg-surface-subtle/35" : ""
                  }`}
                >
                  <div className="flex items-start justify-between gap-2.5">
                    <div className="min-w-0 flex-1 space-y-1">
                      <button
                        type="button"
                        onClick={() => onInspect(resume)}
                        className="text-left text-sm font-semibold text-ink hover:text-brand break-words"
                      >
                        {resume.filename}
                      </button>
                      <div>
                        <CandidateCell resume={resume} parsed={parsed} />
                      </div>
                    </div>
                    {isDeleting ? (
                      <Badge
                        variant="danger"
                        icon={FiLoader}
                        iconClassName="animate-spin"
                        className="shrink-0"
                      >
                        Deleting...
                      </Badge>
                    ) : inFlight ? (
                      <Badge
                        variant={statusMeta.variant}
                        icon={FiLoader}
                        iconClassName="animate-spin"
                        className="shrink-0"
                      >
                        {statusMeta.label}
                      </Badge>
                    ) : (
                      <div className="flex flex-wrap items-center justify-end gap-1.5 shrink-0">
                        <Badge variant={statusMeta.variant}>
                          {statusMeta.label}
                        </Badge>
                        {needsReview && (
                          <Badge variant="warning" icon={FiAlertTriangle}>
                            Needs review
                          </Badge>
                        )}
                      </div>
                    )}
                  </div>

                  {resume.status === "failed" && resume.failure_reason && (
                    <p className="text-xs text-danger-text bg-danger-bg border border-danger-border rounded-md px-3 py-2 leading-snug break-words">
                      {resume.failure_reason}
                    </p>
                  )}

                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-muted">
                    <SkillsCell resume={resume} parsed={parsed} />
                    <span>Uploaded {formatJobDate(resume.uploaded_at)}</span>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      onClick={() => onInspect(resume)}
                    >
                      <FiEye className="h-3.5 w-3.5" aria-hidden="true" />
                      View details
                    </Button>
                    {permissions.canDelete && (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={() => onRequestDelete(resume)}
                        className="text-danger-text hover:text-danger-text hover:bg-danger-bg"
                      >
                        <FiTrash2 className="h-3.5 w-3.5" aria-hidden="true" />
                        Delete
                      </Button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </div>
  );
}
