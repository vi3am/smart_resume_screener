import {
  FiCheckCircle,
  FiEye,
  FiFileText,
  FiRefreshCw,
  FiTrash2,
} from "react-icons/fi";
import { formatJobDate } from "../../utils/jobDomain.js";
import {
  getResumeActionPermissions,
  getResumeStatusMeta,
  parseResumeDataSafe,
} from "../../utils/resumeDomain.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Badge from "../ui/Badge.jsx";
import Button from "../ui/Button.jsx";
import EmptyState from "../ui/EmptyState.jsx";
import Skeleton from "../ui/Skeleton.jsx";

function CandidateCell({ resume, parsed }) {
  if (parsed.name) {
    return <span className="text-sm font-medium text-ink break-words">{parsed.name}</span>;
  }
  if (resume.status === "queued" || resume.status === "processing") {
    return <span className="text-xs text-ink-muted">Pending extraction</span>;
  }
  if (resume.status === "failed") {
    return <span className="text-xs text-ink-muted">Unavailable</span>;
  }
  return <span className="text-xs text-ink-muted">Name not extracted</span>;
}

function SkillsCell({ resume, parsed }) {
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
  error = "",
  statusAnnouncement = "",
  orgContext,
  onRefresh,
  onInspect,
  onRequestDelete,
}) {
  const statusCounts = resumes.reduce(
    (acc, item) => {
      if (item?.status in acc) acc[item.status] += 1;
      return acc;
    },
    { queued: 0, processing: 0, done: 0, failed: 0 },
  );

  const hasInFlight = statusCounts.queued > 0 || statusCounts.processing > 0;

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
          </div>
          {!loading && !error && resumes.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              {statusCounts.done > 0 && (
                <Badge variant="success" dot className="tabular-nums">
                  Completed: {statusCounts.done}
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

        <Button
          type="button"
          variant="secondary"
          size="sm"
          loading={refreshing}
          loadingLabel="Refreshing..."
          disabled={loading}
          onClick={onRefresh}
          className="self-start sm:self-center shrink-0"
        >
          <FiRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          Refresh
        </Button>
      </div>

      <span role="status" aria-live="polite" className="sr-only">
        {statusAnnouncement}
      </span>

      {hasInFlight && !loading && !error && (
        <div className="px-5 py-2.5 bg-info-bg/60 border-b border-info-border text-xs text-info-text">
          Background extraction is still running for {statusCounts.queued + statusCounts.processing} resume(s). Click Refresh to fetch updated processing statuses.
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
          title="No resumes uploaded yet"
          description="Uploaded PDF and DOCX resumes for this job posting will appear here along with their extraction status."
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
                {resumes.map((resume) => {
                  const parsed = parseResumeDataSafe(resume.parsed_data);
                  const statusMeta = getResumeStatusMeta(resume.status);
                  const permissions = getResumeActionPermissions(resume, orgContext);

                  return (
                    <tr
                      key={resume.id}
                      className="hover:bg-surface-hover transition-colors align-top"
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
                        <Badge variant={statusMeta.variant} dot>
                          {statusMeta.label}
                        </Badge>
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
            {resumes.map((resume) => {
              const parsed = parseResumeDataSafe(resume.parsed_data);
              const statusMeta = getResumeStatusMeta(resume.status);
              const permissions = getResumeActionPermissions(resume, orgContext);

              return (
                <li key={resume.id} className="p-4 space-y-3">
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
                    <Badge variant={statusMeta.variant} className="shrink-0">
                      {statusMeta.label}
                    </Badge>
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
