import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  FiArrowRight,
  FiCheckCircle,
  FiClock,
  FiInbox,
  FiLayers,
  FiPlus,
  FiRefreshCw,
  FiSearch,
  FiXCircle,
} from "react-icons/fi";
import { CompactListCard } from "../components/dashboard/DashboardCharts.jsx";
import GlobalNoticeBanner from "../components/feedback/GlobalNoticeBanner.jsx";
import Button from "../components/ui/Button.jsx";
import Input from "../components/ui/Input.jsx";
import Skeleton from "../components/ui/Skeleton.jsx";
import { useAuth } from "../hooks/useAuth.js";
import { useOrganization } from "../hooks/useOrganization.js";
import { formatOrganizationDate } from "../utils/organizationDomain.js";
import { parseOrganizationIdInput } from "../utils/platformAdminDomain.js";
import { loadOrganizationRequestsQueue } from "../utils/platformAdminWorkflow.js";

function RequestStatCard({ label, value, icon, loading }) {
  const Icon = icon;
  return (
    <div className="surface-card rounded-[20px] p-4 sm:p-5 flex flex-col justify-between gap-2.5">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium text-ink-muted">{label}</span>
        <span
          className="h-7 w-7 rounded-full bg-surface-subtle border border-line text-ink flex items-center justify-center shrink-0"
          aria-hidden="true"
        >
          <Icon className="h-3.5 w-3.5" />
        </span>
      </div>
      {loading ? (
        <Skeleton className="h-7 w-12" label={`Loading ${label}`} />
      ) : (
        <p className="text-2xl font-medium font-display text-ink tabular-nums tracking-[-0.03em] leading-none">
          {value ?? "—"}
        </p>
      )}
    </div>
  );
}

export default function PlatformAdminLandingPage() {
  const { user } = useAuth();
  const { activeOrganization, hasOrganizations } = useOrganization();
  const navigate = useNavigate();

  const [reloadNonce, setReloadNonce] = useState(0);
  const fetchKey = `landing:${user?.id ?? "anon"}:${reloadNonce}`;
  const [queueState, setQueueState] = useState({
    key: null,
    requests: [],
    error: "",
  });

  const [lookupIdInput, setLookupIdInput] = useState("");
  const [lookupError, setLookupError] = useState("");

  useEffect(() => {
    let cancelled = false;
    loadOrganizationRequestsQueue().then((result) => {
      if (cancelled) return;
      setQueueState({
        key: fetchKey,
        requests: result.requests,
        error: result.error,
      });
    });
    return () => {
      cancelled = true;
    };
  }, [fetchKey]);

  const loadingQueue = queueState.key !== fetchKey;
  const requests = !loadingQueue ? queueState.requests : [];
  const queueError = !loadingQueue ? queueState.error : "";

  const hasQueueData = !loadingQueue && !queueError;
  const pendingRequests = hasQueueData
    ? requests.filter((req) => req?.status === "pending")
    : [];
  const pendingCount = hasQueueData ? pendingRequests.length : null;
  const approvedCount = hasQueueData
    ? requests.filter((req) => req?.status === "approved").length
    : null;
  const rejectedCount = hasQueueData
    ? requests.filter((req) => req?.status === "rejected").length
    : null;
  const totalCount = hasQueueData ? requests.length : null;

  const pendingItems = pendingRequests.slice(0, 4).map((req) => ({
    key: req.id,
    monogram: req.organization_name,
    title: req.organization_name,
    meta: `#${req.id} · ${formatOrganizationDate(req.created_at)}`,
    badgeText: "Pending",
    badgeVariant: "warning",
    to: "/admin/requests",
  }));

  function handleInspectSubmit(event) {
    event.preventDefault();
    const check = parseOrganizationIdInput(lookupIdInput);
    if (!check.valid) {
      setLookupError(check.error);
      return;
    }
    setLookupError("");
    navigate(`/admin/organizations?organizationId=${check.organizationId}`);
  }

  return (
    <div className="space-y-6">
      <section className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-2.5 min-w-0">
          <h1 className="text-2xl sm:text-[28px] font-medium font-display text-ink tracking-[-0.035em]">
            Platform Administration
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          {user && (
            <div
              className="inline-flex items-center gap-2 rounded-full border border-line bg-surface px-3.5 py-1.5 text-xs shadow-2xs"
              aria-label="Signed-in platform administrator"
            >
              <span className="h-2 w-2 rounded-full bg-role-platform-dot shrink-0" aria-hidden="true" />
              <span className="font-medium text-ink">
                {user.full_name?.trim() || user.email}
              </span>
              {user.full_name?.trim() && (
                <span className="text-ink-muted hidden sm:inline">· {user.email}</span>
              )}
            </div>
          )}

          {hasOrganizations && (
            <Button
              as={Link}
              to={activeOrganization ? "/workspace" : "/select-organization"}
              variant="secondary"
              size="sm"
            >
              <FiLayers className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Workspace</span>
              <FiArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Button>
          )}
        </div>
      </section>

      {queueError && (
        <GlobalNoticeBanner
          variant="warning"
          title="Couldn't load organization requests"
          message={queueError}
          action={
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => setReloadNonce((prev) => prev + 1)}
            >
              <FiRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Retry
            </Button>
          }
        />
      )}

      <section aria-label="Organization request queue summary">
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          <RequestStatCard
            label="Pending"
            value={pendingCount}
            icon={FiClock}
            loading={loadingQueue}
          />
          <RequestStatCard
            label="Approved"
            value={approvedCount}
            icon={FiCheckCircle}
            loading={loadingQueue}
          />
          <RequestStatCard
            label="Rejected"
            value={rejectedCount}
            icon={FiXCircle}
            loading={loadingQueue}
          />
          <RequestStatCard
            label="Total requests"
            value={totalCount}
            icon={FiInbox}
            loading={loadingQueue}
          />
        </div>
      </section>

      <section
        className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch"
        aria-label="Platform administration sections"
      >
        <div className="lg:col-span-7 flex flex-col [&>*]:flex-1">
          <CompactListCard
            title="Organization requests"
            count={pendingCount}
            actionTo="/admin/requests"
            actionLabel="View all"
            items={pendingItems}
            emptyTitle="No pending requests"
            loading={loadingQueue}
          />
        </div>

        <div className="lg:col-span-5 surface-card rounded-[20px] p-5 flex flex-col justify-between gap-4">
          <div className="flex items-center justify-between gap-3">
            <h2 className="text-sm font-semibold text-ink">Organization governance</h2>
            <Link
              to="/admin/organizations"
              className="inline-flex items-center gap-1 text-xs font-medium text-ink-muted hover:text-ink transition-colors shrink-0"
            >
              <span>Open</span>
              <FiArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </div>

          <form onSubmit={handleInspectSubmit} className="space-y-2.5" noValidate>
            <div className="flex items-start gap-2">
              <div className="flex-1 min-w-0">
                <label htmlFor="admin-quick-org-id" className="sr-only">
                  Organization ID
                </label>
                <Input
                  id="admin-quick-org-id"
                  type="text"
                  inputMode="numeric"
                  value={lookupIdInput}
                  onChange={(event) => {
                    setLookupIdInput(event.target.value);
                    if (lookupError) setLookupError("");
                  }}
                  leadingIcon={FiSearch}
                  placeholder="Organization ID (e.g. 12)"
                  invalid={Boolean(lookupError)}
                />
                {lookupError && (
                  <p className="text-xs text-danger-text mt-1">{lookupError}</p>
                )}
              </div>
              <Button type="submit" variant="primary" size="md" className="shrink-0">
                Inspect
              </Button>
            </div>
          </form>

          <div className="pt-3 border-t border-line flex items-center justify-between gap-2">
            <Button as={Link} to="/admin/organizations" variant="secondary" size="sm">
              <FiPlus className="h-3.5 w-3.5" aria-hidden="true" />
              Create organization
            </Button>
          </div>
        </div>
      </section>

      <p className="text-[11px] text-ink-muted pt-1">
        Scope: Global organization listing, global user directories, and audit-log search are not provided by the current API.
      </p>
    </div>
  );
}
