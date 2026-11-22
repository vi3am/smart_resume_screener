import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  FiArrowRight,
  FiInbox,
  FiRefreshCw,
  FiShield,
  FiSliders,
} from "react-icons/fi";
import GlobalNoticeBanner from "../components/feedback/GlobalNoticeBanner.jsx";
import Badge from "../components/ui/Badge.jsx";
import Button from "../components/ui/Button.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import Skeleton from "../components/ui/Skeleton.jsx";
import { useAuth } from "../hooks/useAuth.js";
import { loadPendingRequestCount } from "../utils/platformAdminWorkflow.js";

export default function PlatformAdminLandingPage() {
  const { user } = useAuth();
  const [reloadNonce, setReloadNonce] = useState(0);
  const fetchKey = `landing:${user?.id ?? "anon"}:${reloadNonce}`;
  const [pendingState, setPendingState] = useState({
    key: null,
    count: null,
    error: "",
  });

  useEffect(() => {
    let cancelled = false;
    loadPendingRequestCount().then((result) => {
      if (cancelled) return;
      setPendingState({
        key: fetchKey,
        count: result.count,
        error: result.error,
      });
    });
    return () => {
      cancelled = true;
    };
  }, [fetchKey]);

  const loadingPending = pendingState.key !== fetchKey;
  const pendingCount = !loadingPending ? pendingState.count : null;
  const pendingError = !loadingPending ? pendingState.error : "";

  return (
    <div className="space-y-6">
      <PageHeader
        title="Platform Administration"
        description="Manage platform-level organization creation requests, workspace provisioning, and organization lifecycle governance."
        badge={
          <Badge variant="brand" icon={FiShield}>
            Platform Admin
          </Badge>
        }
      />

      {user && (
        <section
          className="surface-card px-5 py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
          aria-label="Signed-in platform administrator"
        >
          <div className="min-w-0">
            <p className="text-xs font-semibold text-ink-muted">
              Authenticated administrator
            </p>
            <p className="text-sm font-semibold text-ink mt-0.5 break-words">
              {user.full_name?.trim() || user.email}
            </p>
            {user.full_name?.trim() && (
              <p className="text-xs text-ink-muted break-all">{user.email}</p>
            )}
          </div>
          <p className="text-xs text-ink-secondary max-w-md leading-relaxed">
            Platform Admin privileges operate globally across governance tools
            without requiring membership in individual organizations.
          </p>
        </section>
      )}

      {pendingError && (
        <GlobalNoticeBanner
          variant="warning"
          title="Could not load pending request count"
          message={pendingError}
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

      <section
        className="grid grid-cols-1 md:grid-cols-2 gap-4"
        aria-label="Platform administration sections"
      >
        <div className="surface-card p-6 flex flex-col justify-between gap-5">
          <div className="space-y-3">
            <div className="flex items-start justify-between gap-3">
              <span
                className="h-9 w-9 rounded-lg bg-brand-soft border border-brand-border text-brand flex items-center justify-center shrink-0"
                aria-hidden="true"
              >
                <FiInbox className="h-4 w-4" />
              </span>
              {loadingPending ? (
                <Skeleton className="h-6 w-24" label="Loading pending requests count" />
              ) : pendingCount !== null ? (
                <Badge variant={pendingCount > 0 ? "warning" : "neutral"} className="tabular-nums">
                  {pendingCount} pending {pendingCount === 1 ? "request" : "requests"}
                </Badge>
              ) : null}
            </div>

            <div>
              <h2 className="text-base font-bold text-ink">Organization requests</h2>
              <p className="text-sm text-ink-secondary mt-1.5 leading-relaxed">
                Review incoming requests submitted by users to create new
                organizations, inspect request details, and approve or reject
                requests with optional notes.
              </p>
            </div>
          </div>

          <div>
            <Button as={Link} to="/admin/requests" variant="primary">
              <span>Open organization requests</span>
              <FiArrowRight className="h-4 w-4" aria-hidden="true" />
            </Button>
          </div>
        </div>

        <div className="surface-card p-6 flex flex-col justify-between gap-5">
          <div className="space-y-3">
            <div className="flex items-start justify-between gap-3">
              <span
                className="h-9 w-9 rounded-lg bg-surface-subtle border border-line text-ink-secondary flex items-center justify-center shrink-0"
                aria-hidden="true"
              >
                <FiSliders className="h-4 w-4" />
              </span>
            </div>

            <div>
              <h2 className="text-base font-bold text-ink">Organization governance</h2>
              <p className="text-sm text-ink-secondary mt-1.5 leading-relaxed">
                Create organizations directly, inspect organization lifecycle
                status by ID, suspend or reactivate workspaces, and perform
                platform ownership recovery when an owner account is inactive.
              </p>
            </div>
          </div>

          <div>
            <Button as={Link} to="/admin/organizations" variant="secondary">
              <span>Open organization governance</span>
              <FiArrowRight className="h-4 w-4" aria-hidden="true" />
            </Button>
          </div>
        </div>
      </section>

      <GlobalNoticeBanner
        variant="info"
        title="Platform scope boundaries"
        message="This console surfaces only verified backend administrative capabilities. Global organization listing, global user directories, cross-organization analytics, and audit-log search are not provided by the current API."
      />
    </div>
  );
}
