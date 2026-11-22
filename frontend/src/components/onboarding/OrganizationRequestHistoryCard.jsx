import { FiClock, FiRefreshCw, FiXCircle } from "react-icons/fi";
import { formatOrganizationRequestStatus } from "../../context/onboardingLogic.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Badge from "../ui/Badge.jsx";
import Button from "../ui/Button.jsx";
import EmptyState from "../ui/EmptyState.jsx";
import Skeleton from "../ui/Skeleton.jsx";

function formatTimestamp(isoString) {
  if (!isoString) return "";
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) return "";
  return parsed.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export default function OrganizationRequestHistoryCard({
  requests,
  loading,
  error,
  cancellingId,
  refreshingMembership,
  showMembershipRefreshPrompt,
  onRetry,
  onCancelRequest,
  onRefreshAccess,
}) {
  return (
    <section
      className="surface-card overflow-hidden"
      aria-labelledby="org-requests-history-heading"
    >
      <div className="px-6 py-4 border-b border-line flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="org-requests-history-heading" className="text-sm font-semibold text-ink">
            Your organization requests
          </h2>
          <p className="text-xs text-ink-muted mt-0.5">
            Track the review status of workspace creation requests you have submitted.
          </p>
        </div>

        <Button
          type="button"
          variant="secondary"
          size="sm"
          loading={loading || refreshingMembership}
          loadingLabel="Refreshing..."
          onClick={onRefreshAccess}
        >
          <FiRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          Refresh status
        </Button>
      </div>

      <div className="p-6 space-y-4">
        {showMembershipRefreshPrompt && (
          <GlobalNoticeBanner
            variant="success"
            title="An organization request was approved"
            message="Refresh your workspace access to load your updated organization memberships."
            action={
              <Button
                type="button"
                variant="secondary"
                size="sm"
                loading={refreshingMembership}
                loadingLabel="Checking access..."
                onClick={onRefreshAccess}
              >
                Check workspace access
              </Button>
            }
          />
        )}

        {error && (
          <GlobalNoticeBanner
            variant="error"
            message={error}
            action={
              <Button type="button" variant="secondary" size="sm" onClick={onRetry}>
                Try again
              </Button>
            }
          />
        )}

        {loading ? (
          <div className="space-y-3" role="status" aria-live="polite">
            <Skeleton className="h-14 w-full" />
            <Skeleton className="h-14 w-full" />
            <span className="sr-only">Loading your organization requests...</span>
          </div>
        ) : requests.length === 0 ? (
          <EmptyState
            icon={FiClock}
            title="No organization requests yet"
            description="When you submit a request for a new organization workspace, its review status will appear here."
            className="border-dashed shadow-none"
          />
        ) : (
          <ul className="divide-y divide-line border border-line rounded-lg overflow-hidden">
            {requests.map((request) => {
              const statusMeta = formatOrganizationRequestStatus(request.status);
              const submittedDate = formatTimestamp(request.created_at);
              const reviewedDate = formatTimestamp(request.reviewed_at);
              const isCancelling = cancellingId === request.id;

              return (
                <li
                  key={request.id}
                  className="p-4 bg-surface flex flex-col sm:flex-row sm:items-start justify-between gap-4"
                >
                  <div className="min-w-0 flex-1 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-sm text-ink break-words">
                        {request.organization_name}
                      </span>
                      <Badge variant={statusMeta.variant}>{statusMeta.label}</Badge>
                    </div>

                    {request.justification && (
                      <p className="text-xs text-ink-secondary leading-relaxed break-words">
                        {request.justification}
                      </p>
                    )}

                    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-muted">
                      {submittedDate && <span>Submitted {submittedDate}</span>}
                      {reviewedDate && <span>Reviewed {reviewedDate}</span>}
                    </div>

                    {request.review_note && (
                      <p className="text-xs text-ink-secondary bg-surface-subtle border border-line rounded-md px-3 py-2 mt-2">
                        <span className="font-semibold text-ink">Reviewer note: </span>
                        {request.review_note}
                      </p>
                    )}
                  </div>

                  {request.status === "pending" && (
                    <div className="shrink-0">
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        loading={isCancelling}
                        loadingLabel="Cancelling..."
                        onClick={() => onCancelRequest(request.id)}
                      >
                        {!isCancelling && (
                          <FiXCircle className="h-3.5 w-3.5" aria-hidden="true" />
                        )}
                        Cancel request
                      </Button>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </section>
  );
}
