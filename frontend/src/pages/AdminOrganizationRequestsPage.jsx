import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  FiCheckCircle,
  FiEye,
  FiInbox,
  FiRefreshCw,
  FiXCircle,
} from "react-icons/fi";
import RequestDetailDialog from "../components/admin/RequestDetailDialog.jsx";
import RequestReviewDialog from "../components/admin/RequestReviewDialog.jsx";
import GlobalNoticeBanner from "../components/feedback/GlobalNoticeBanner.jsx";
import Badge from "../components/ui/Badge.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import Select from "../components/ui/Select.jsx";
import Skeleton from "../components/ui/Skeleton.jsx";
import { useAuth } from "../hooks/useAuth.js";
import { formatOrganizationDateTime } from "../utils/organizationDomain.js";
import {
  canReviewOrganizationRequest,
  getRequestStatusMeta,
  REQUEST_STATUS_FILTERS,
} from "../utils/platformAdminDomain.js";
import {
  loadOrganizationRequestDetail,
  loadOrganizationRequestsQueue,
  submitApproveRequest,
  submitRejectRequest,
} from "../utils/platformAdminWorkflow.js";

const EMPTY_REQUESTS = [];

export default function AdminOrganizationRequestsPage() {
  const { user } = useAuth();
  const [statusFilter, setStatusFilter] = useState("");
  const [reloadNonce, setReloadNonce] = useState(0);

  const fetchKey = `${statusFilter}:${reloadNonce}`;
  const [queueState, setQueueState] = useState({
    key: null,
    items: [],
    error: "",
  });

  const [successInfo, setSuccessInfo] = useState(null);

  const [detailTargetId, setDetailTargetId] = useState(null);
  const [detailReloadNonce, setDetailReloadNonce] = useState(0);
  const detailFetchKey = detailTargetId !== null
    ? `${detailTargetId}:${detailReloadNonce}`
    : null;
  const [detailState, setDetailState] = useState({
    key: null,
    request: null,
    error: "",
  });

  const [reviewModal, setReviewModal] = useState(null); // { mode: "approve"|"reject", request }
  const [reviewSubmitting, setReviewSubmitting] = useState(false);
  const [reviewError, setReviewError] = useState("");

  useEffect(() => {
    let cancelled = false;
    loadOrganizationRequestsQueue({ statusFilter }).then((result) => {
      if (cancelled) return;
      setQueueState({
        key: fetchKey,
        items: result.requests,
        error: result.error,
      });
    });
    return () => {
      cancelled = true;
    };
  }, [statusFilter, fetchKey]);

  useEffect(() => {
    if (detailTargetId === null || detailFetchKey === null) return undefined;
    let cancelled = false;

    loadOrganizationRequestDetail({ requestId: detailTargetId }).then((result) => {
      if (cancelled) return;
      setDetailState({
        key: detailFetchKey,
        request: result.request,
        error: result.error,
      });
    });

    return () => {
      cancelled = true;
    };
  }, [detailTargetId, detailFetchKey]);

  const reloadQueue = useCallback(() => {
    setReloadNonce((prev) => prev + 1);
  }, []);

  const isQueueCurrent = queueState.key === fetchKey;
  const loadingQueue = !isQueueCurrent;
  const requests = isQueueCurrent ? queueState.items : EMPTY_REQUESTS;
  const queueError = isQueueCurrent ? queueState.error : "";

  const isDetailCurrent = detailFetchKey !== null && detailState.key === detailFetchKey;
  const loadingDetail = detailTargetId !== null && !isDetailCurrent;
  const detailRequest = isDetailCurrent ? detailState.request : null;
  const detailError = isDetailCurrent ? detailState.error : "";

  function openDetail(requestId) {
    setDetailTargetId(requestId);
    setDetailReloadNonce((prev) => prev + 1);
  }

  function openReview(mode, request) {
    setReviewError("");
    setReviewModal({ mode, request });
  }

  async function handleConfirmReview(noteValue) {
    if (!reviewModal || reviewSubmitting) return;
    setReviewSubmitting(true);
    setReviewError("");

    const { mode, request } = reviewModal;
    const result = mode === "approve"
      ? await submitApproveRequest({
          request,
          reviewNote: noteValue,
          currentUser: user,
          statusFilter,
        })
      : await submitRejectRequest({
          request,
          reason: noteValue,
          currentUser: user,
          statusFilter,
        });

    setReviewSubmitting(false);

    if (!result.ok) {
      setReviewError(result.errorMessage);
      if (result.status === 409) {
        reloadQueue();
        if (detailTargetId === request.id) {
          setDetailReloadNonce((prev) => prev + 1);
        }
      }
      return;
    }

    setReviewModal(null);
    setQueueState({
      key: fetchKey,
      items: result.requests,
      error: result.queueError,
    });
    if (detailTargetId === request.id && detailFetchKey) {
      setDetailState({
        key: detailFetchKey,
        request: result.request,
        error: "",
      });
    }

    if (mode === "approve") {
      setSuccessInfo({
        title: `Approved request #${result.request.id} ("${result.request.organization_name}")`,
        message: result.request.organization_id != null
          ? `Created Organization #${result.request.organization_id} with User #${result.request.requested_by} as initial Owner.`
          : "Organization request approved.",
        organizationId: result.request.organization_id ?? null,
      });
    } else {
      setSuccessInfo({
        title: `Rejected request #${result.request.id} ("${result.request.organization_name}")`,
        message: result.request.review_note
          ? `Recorded reason: "${result.request.review_note}".`
          : "The request was marked as rejected.",
        organizationId: null,
      });
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Organization requests"
        action={
          <Button
            type="button"
            variant="secondary"
            disabled={loadingQueue}
            onClick={reloadQueue}
          >
            <FiRefreshCw className="h-4 w-4" aria-hidden="true" />
            Refresh queue
          </Button>
        }
      />

      {successInfo && (
        <GlobalNoticeBanner
          variant="success"
          title={successInfo.title}
          message={successInfo.message}
          onDismiss={() => setSuccessInfo(null)}
          action={
            successInfo.organizationId != null ? (
              <Button
                as={Link}
                to={`/admin/organizations?organizationId=${successInfo.organizationId}`}
                variant="secondary"
                size="sm"
              >
                Inspect Organization #{successInfo.organizationId}
              </Button>
            ) : null
          }
        />
      )}

      <section className="surface-card overflow-hidden" aria-labelledby="admin-requests-queue-heading">
        <div className="px-5 py-4 border-b border-line flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2 min-w-0">
            <h2 id="admin-requests-queue-heading" className="text-base font-bold text-ink">
              Request queue
            </h2>
            {!loadingQueue && !queueError && (
              <span className="text-xs font-medium text-ink-muted tabular-nums">
                · {requests.length} {requests.length === 1 ? "request" : "requests"}
              </span>
            )}
          </div>

          <div className="flex items-center gap-2.5 w-full sm:w-auto">
            <label
              htmlFor="admin-requests-status-filter"
              className="text-xs font-semibold text-ink-muted whitespace-nowrap"
            >
              Status filter
            </label>
            <div className="flex-1 sm:w-44">
              <Select
                id="admin-requests-status-filter"
                value={statusFilter}
                onChange={(event) => setStatusFilter(event.target.value)}
              >
                {REQUEST_STATUS_FILTERS.map((opt) => (
                  <option key={opt.value || "all"} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </Select>
            </div>
          </div>
        </div>

        {loadingQueue && (
          <div className="p-5 space-y-3" role="status" aria-live="polite">
            {[0, 1, 2].map((idx) => (
              <div key={idx} className="flex items-center justify-between gap-4 py-1">
                <div className="space-y-2 flex-1 min-w-0">
                  <Skeleton
                    className="h-4 w-56 max-w-full"
                    label={idx === 0 ? "Loading organization requests" : undefined}
                  />
                  <Skeleton className="h-3 w-40 max-w-full" />
                </div>
                <Skeleton className="h-6 w-20 shrink-0" />
              </div>
            ))}
          </div>
        )}

        {!loadingQueue && queueError && (
          <div className="p-5">
            <GlobalNoticeBanner
              variant="error"
              title="Unable to load organization requests"
              message={queueError}
              action={
                <Button type="button" variant="secondary" size="sm" onClick={reloadQueue}>
                  <FiRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                  Retry
                </Button>
              }
            />
          </div>
        )}

        {!loadingQueue && !queueError && requests.length === 0 && (
          <div className="p-5">
            <EmptyState
              icon={FiInbox}
              title="No organization requests found"
              description={
                statusFilter
                  ? `No organization requests currently have status "${statusFilter}".`
                  : "No organization creation requests have been submitted yet."
              }
              className="border-0 shadow-none p-4"
            />
          </div>
        )}

        {!loadingQueue && !queueError && requests.length > 0 && (
          <>
            {/* Desktop table */}
            <div className="hidden md:block overflow-x-auto">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">ID</th>
                    <th scope="col">Organization</th>
                    <th scope="col">Requester</th>
                    <th scope="col">Status</th>
                    <th scope="col">Submitted</th>
                    <th scope="col" className="text-right">
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {requests.map((req) => {
                    const statusMeta = getRequestStatusMeta(req.status);
                    const reviewCheck = canReviewOrganizationRequest(req, user);
                    const isSelfPending =
                      statusMeta.isPending && Number(req.requested_by) === Number(user?.id);
                    return (
                      <tr key={req.id} className="hover:bg-surface-hover transition-colors">
                        <td className="font-mono text-xs text-ink-muted whitespace-nowrap">
                          #{req.id}
                        </td>
                        <td className="min-w-0">
                          <div className="flex flex-wrap items-center gap-2">
                            <p className="font-semibold text-ink break-words">
                              {req.organization_name}
                            </p>
                            {isSelfPending && (
                              <Badge variant="warning" className="text-[11px]">
                                Self-request · Another admin required
                              </Badge>
                            )}
                          </div>
                          {req.justification && (
                            <p className="text-xs text-ink-muted truncate max-w-xs mt-0.5">
                              {req.justification}
                            </p>
                          )}
                          {req.organization_id != null && (
                            <Link
                              to={`/admin/organizations?organizationId=${req.organization_id}`}
                              className="inline-block mt-1 text-xs font-medium text-brand hover:text-brand-hover underline underline-offset-2"
                            >
                              Org #{req.organization_id}
                            </Link>
                          )}
                        </td>
                        <td className="text-xs text-ink-secondary whitespace-nowrap">
                          User #{req.requested_by}
                        </td>
                        <td>
                          <Badge variant={statusMeta.variant}>{statusMeta.label}</Badge>
                        </td>
                        <td className="text-xs text-ink-secondary whitespace-nowrap">
                          {formatOrganizationDateTime(req.created_at)}
                        </td>
                        <td>
                          <div className="flex flex-wrap items-center justify-end gap-2">
                            <Button
                              type="button"
                              variant="secondary"
                              size="sm"
                              aria-label={`Inspect request ${req.id}`}
                              onClick={() => openDetail(req.id)}
                            >
                              <FiEye className="h-3.5 w-3.5" aria-hidden="true" />
                              Inspect
                            </Button>
                            {reviewCheck.allowed && (
                              <>
                                <Button
                                  type="button"
                                  variant="primary"
                                  size="sm"
                                  aria-label={`Approve request ${req.id}`}
                                  onClick={() => openReview("approve", req)}
                                >
                                  <FiCheckCircle className="h-3.5 w-3.5" aria-hidden="true" />
                                  Approve
                                </Button>
                                <Button
                                  type="button"
                                  variant="ghost"
                                  size="sm"
                                  aria-label={`Reject request ${req.id}`}
                                  onClick={() => openReview("reject", req)}
                                  className="text-danger-text hover:bg-danger-bg hover:text-danger-text"
                                >
                                  <FiXCircle className="h-3.5 w-3.5" aria-hidden="true" />
                                  Reject
                                </Button>
                              </>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {/* Mobile stacked cards */}
            <ul className="md:hidden divide-y divide-line">
              {requests.map((req) => {
                const statusMeta = getRequestStatusMeta(req.status);
                const reviewCheck = canReviewOrganizationRequest(req, user);
                const isSelfPending =
                  statusMeta.isPending && Number(req.requested_by) === Number(user?.id);
                return (
                  <li key={req.id} className="p-4 space-y-2.5">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0 flex-1">
                        <p className="text-xs font-mono text-ink-muted">#{req.id}</p>
                        <p className="text-sm font-semibold text-ink break-words">
                          {req.organization_name}
                        </p>
                        {isSelfPending && (
                          <Badge variant="warning" className="text-[11px] mt-1">
                            Self-request · Another admin required
                          </Badge>
                        )}
                      </div>
                      <Badge variant={statusMeta.variant}>{statusMeta.label}</Badge>
                    </div>

                    <p className="text-xs text-ink-muted">
                      Requester User #{req.requested_by} ·{" "}
                      {formatOrganizationDateTime(req.created_at)}
                    </p>

                    {req.justification && (
                      <p className="text-xs text-ink-secondary leading-relaxed break-words">
                        {req.justification}
                      </p>
                    )}

                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        aria-label={`Inspect request ${req.id}`}
                        onClick={() => openDetail(req.id)}
                      >
                        Inspect details
                      </Button>
                      {reviewCheck.allowed && (
                        <>
                          <Button
                            type="button"
                            variant="primary"
                            size="sm"
                            aria-label={`Approve request ${req.id}`}
                            onClick={() => openReview("approve", req)}
                          >
                            Approve
                          </Button>
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            aria-label={`Reject request ${req.id}`}
                            onClick={() => openReview("reject", req)}
                            className="text-danger-text hover:bg-danger-bg hover:text-danger-text"
                          >
                            Reject
                          </Button>
                        </>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </section>

      <RequestDetailDialog
        open={detailTargetId !== null}
        request={detailRequest}
        loading={loadingDetail}
        error={detailError}
        currentUser={user}
        onRetry={() => setDetailReloadNonce((prev) => prev + 1)}
        onApprove={(req) => openReview("approve", req)}
        onReject={(req) => openReview("reject", req)}
        onClose={() => setDetailTargetId(null)}
      />

      {reviewModal && (
        <RequestReviewDialog
          key={`${reviewModal.mode}-${reviewModal.request.id}`}
          open
          mode={reviewModal.mode}
          request={reviewModal.request}
          submitting={reviewSubmitting}
          serverError={reviewError}
          onConfirm={handleConfirmReview}
          onClose={() => {
            if (!reviewSubmitting) setReviewModal(null);
          }}
        />
      )}
    </div>
  );
}
