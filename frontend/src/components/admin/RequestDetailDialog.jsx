import { Link } from "react-router-dom";
import { FiCheckCircle, FiFileText, FiRefreshCw, FiXCircle } from "react-icons/fi";
import { formatOrganizationDateTime } from "../../utils/organizationDomain.js";
import {
  canReviewOrganizationRequest,
  getRequestStatusMeta,
} from "../../utils/platformAdminDomain.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import OrganizationDialogFrame from "../organization/OrganizationDialogFrame.jsx";
import Badge from "../ui/Badge.jsx";
import Button from "../ui/Button.jsx";
import Skeleton from "../ui/Skeleton.jsx";

function DetailRow({ label, children }) {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-3 gap-1 sm:gap-4 px-4 py-3 bg-surface">
      <dt className="text-xs font-semibold text-ink-muted">{label}</dt>
      <dd className="sm:col-span-2 text-ink min-w-0 break-words">{children}</dd>
    </div>
  );
}

export default function RequestDetailDialog({
  open,
  request = null,
  loading = false,
  error = "",
  currentUser,
  onRetry,
  onApprove,
  onReject,
  onClose,
}) {
  const statusMeta = getRequestStatusMeta(request?.status);
  const reviewCheck = canReviewOrganizationRequest(request, currentUser);

  return (
    <OrganizationDialogFrame
      open={open}
      title={request ? `Organization request #${request.id}` : "Organization request details"}
      description="Inspect the submitted request metadata and review status."
      icon={FiFileText}
      tone="brand"
      busy={false}
      onClose={onClose}
    >
      {loading && (
        <div className="space-y-3" role="status" aria-live="polite">
          <Skeleton className="h-5 w-48" label="Loading request details" />
          <Skeleton className="h-28 w-full" />
        </div>
      )}

      {!loading && error && (
        <GlobalNoticeBanner
          variant="error"
          title="Unable to load request details"
          message={error}
          action={
            onRetry ? (
              <Button type="button" variant="secondary" size="sm" onClick={onRetry}>
                <FiRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                Retry
              </Button>
            ) : null
          }
        />
      )}

      {!loading && !error && request && (
        <div className="space-y-4">
          <dl className="divide-y divide-line border border-line rounded-lg text-sm overflow-hidden">
            <DetailRow label="Request ID">
              <span className="font-mono text-xs">#{request.id}</span>
            </DetailRow>
            <DetailRow label="Organization name">
              <span className="font-semibold">{request.organization_name}</span>
            </DetailRow>
            <DetailRow label="Status">
              <Badge variant={statusMeta.variant}>{statusMeta.label}</Badge>
            </DetailRow>
            <DetailRow label="Requester">
              User #{request.requested_by}
            </DetailRow>
            <DetailRow label="Justification">
              {request.justification ? (
                <p className="whitespace-pre-wrap text-ink-secondary">{request.justification}</p>
              ) : (
                <span className="text-ink-muted">No justification provided</span>
              )}
            </DetailRow>
            <DetailRow label="Submitted">
              {formatOrganizationDateTime(request.created_at)}
            </DetailRow>
            {request.reviewed_by != null && (
              <DetailRow label="Reviewed by">User #{request.reviewed_by}</DetailRow>
            )}
            {request.reviewed_at && (
              <DetailRow label="Reviewed at">
                {formatOrganizationDateTime(request.reviewed_at)}
              </DetailRow>
            )}
            {request.review_note && (
              <DetailRow label="Review note">
                <p className="whitespace-pre-wrap text-ink-secondary">{request.review_note}</p>
              </DetailRow>
            )}
            {request.cancelled_at && (
              <DetailRow label="Cancelled at">
                {formatOrganizationDateTime(request.cancelled_at)}
              </DetailRow>
            )}
            {request.organization_id != null && (
              <DetailRow label="Created organization">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs font-semibold">
                    Organization #{request.organization_id}
                  </span>
                  <Link
                    to={`/admin/organizations?organizationId=${request.organization_id}`}
                    className="text-xs font-semibold text-brand hover:text-brand-hover underline underline-offset-2"
                  >
                    Inspect governance status
                  </Link>
                </div>
              </DetailRow>
            )}
          </dl>

          {!reviewCheck.allowed && (
            <GlobalNoticeBanner
              variant="info"
              title="Review actions unavailable"
              message={reviewCheck.reason}
            />
          )}

          <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2.5 pt-1">
            <Button type="button" variant="secondary" onClick={() => onClose?.()}>
              Close
            </Button>
            {reviewCheck.allowed && (
              <>
                <Button
                  type="button"
                  variant="danger"
                  onClick={() => onReject?.(request)}
                >
                  <FiXCircle className="h-4 w-4" aria-hidden="true" />
                  Reject request
                </Button>
                <Button
                  type="button"
                  variant="primary"
                  onClick={() => onApprove?.(request)}
                >
                  <FiCheckCircle className="h-4 w-4" aria-hidden="true" />
                  Approve request
                </Button>
              </>
            )}
          </div>
        </div>
      )}
    </OrganizationDialogFrame>
  );
}
