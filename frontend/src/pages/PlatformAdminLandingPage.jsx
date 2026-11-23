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
      <section className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2.5">
            <Badge variant="brand" icon={FiShield}>
              Platform Admin
            </Badge>
            <span className="text-xs text-[#9a9a9a]">System governance</span>
          </div>
          <h1 className="text-2xl sm:text-[30px] font-medium font-display text-ink tracking-[-0.035em]">
            Platform Administration
          </h1>
        </div>

        {user && (
          <div
            className="inline-flex items-center gap-2.5 rounded-full border border-line bg-white px-3.5 py-1.5 text-xs shadow-2xs self-start sm:self-auto"
            aria-label="Signed-in platform administrator"
          >
            <span className="h-2 w-2 rounded-full bg-ink shrink-0" aria-hidden="true" />
            <span className="font-medium text-ink">
              {user.full_name?.trim() || user.email}
            </span>
            {user.full_name?.trim() && (
              <span className="text-ink-muted hidden sm:inline">· {user.email}</span>
            )}
          </div>
        )}
      </section>

      {pendingError && (
        <GlobalNoticeBanner
          variant="warning"
          title="Couldn't load pending requests"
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
        <div className="relative overflow-hidden surface-card p-6 flex flex-col justify-between gap-6">
          <div
            className="pointer-events-none absolute top-0 right-0 h-24 w-28 kd-dot-corner"
            aria-hidden="true"
          />
          <div className="relative z-10 space-y-3">
            <div className="flex items-center justify-between gap-3">
              <span
                className="h-9 w-9 rounded-full bg-surface-subtle border border-line text-ink flex items-center justify-center shrink-0"
                aria-hidden="true"
              >
                <FiInbox className="h-4 w-4" />
              </span>
              {loadingPending ? (
                <Skeleton className="h-6 w-24" label="Loading pending requests count" />
              ) : pendingCount !== null ? (
                <Badge variant={pendingCount > 0 ? "warning" : "neutral"} className="tabular-nums">
                  {pendingCount} pending
                </Badge>
              ) : null}
            </div>

            <div>
              <h2 className="text-base font-semibold text-ink">Organization requests</h2>
              <p className="text-sm text-ink-secondary mt-1">
                Review incoming workspace requests and approve or reject provisioning.
              </p>
            </div>
          </div>

          <div className="relative z-10">
            <div className="kd-glow-wrap">
              <Button as={Link} to="/admin/requests" variant="primary">
                <span>Review requests</span>
                <FiArrowRight className="h-4 w-4" aria-hidden="true" />
              </Button>
            </div>
          </div>
        </div>

        <div className="relative overflow-hidden surface-card p-6 flex flex-col justify-between gap-6">
          <div
            className="pointer-events-none absolute top-0 right-0 h-24 w-28 kd-dot-corner"
            aria-hidden="true"
          />
          <div className="relative z-10 space-y-3">
            <div className="flex items-center justify-between gap-3">
              <span
                className="h-9 w-9 rounded-full bg-surface-subtle border border-line text-ink flex items-center justify-center shrink-0"
                aria-hidden="true"
              >
                <FiSliders className="h-4 w-4" />
              </span>
            </div>

            <div>
              <h2 className="text-base font-semibold text-ink">Organization governance</h2>
              <p className="text-sm text-ink-secondary mt-1">
                Create workspaces directly, inspect status by ID, or transfer ownership.
              </p>
            </div>
          </div>

          <div className="relative z-10">
            <Button as={Link} to="/admin/organizations" variant="secondary">
              <span>Open governance</span>
              <FiArrowRight className="h-4 w-4" aria-hidden="true" />
            </Button>
          </div>
        </div>
      </section>

      <p className="text-xs text-ink-muted pt-1">
        Scope: Global organization listing, global user directories, and audit-log search are not provided by the current API.
      </p>
    </div>
  );
}
