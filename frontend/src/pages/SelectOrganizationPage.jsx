import { useEffect, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { FiAlertTriangle, FiArrowRight, FiCheck, FiCompass, FiShield } from "react-icons/fi";
import GlobalNoticeBanner from "../components/feedback/GlobalNoticeBanner.jsx";
import Badge from "../components/ui/Badge.jsx";
import Button from "../components/ui/Button.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import RoleBadge from "../components/ui/RoleBadge.jsx";
import {
  consumeOneTimeLocationFlag,
  resolveSafeRedirectPath,
} from "../context/authValidation.js";
import { useAuth } from "../hooks/useAuth.js";
import { useOrganization } from "../hooks/useOrganization.js";

function getOrgMonogram(name) {
  if (typeof name !== "string" || !name.trim()) return "O";
  return name.trim().charAt(0).toUpperCase();
}

export default function SelectOrganizationPage() {
  const { isPlatformAdmin } = useAuth();
  const {
    organizations,
    hasOrganizations,
    activeOrganizationId,
    suspendedOrganizations,
    selectOrganization,
  } = useOrganization();
  const location = useLocation();
  const navigate = useNavigate();

  const acceptedMeta = location.state?.invitationAccepted;
  const initialNotice = acceptedMeta
    ? `You have joined ${acceptedMeta.organizationName} as ${acceptedMeta.role}. Select a workspace below to open it.`
    : location.state?.membershipRefreshed
      ? "Your organization memberships have been updated. Select a workspace below to open it."
      : "";
  const [notice, setNotice] = useState(initialNotice);

  useEffect(() => {
    const accepted = consumeOneTimeLocationFlag(location.state, "invitationAccepted");
    const refreshed = consumeOneTimeLocationFlag(accepted.nextState, "membershipRefreshed");
    if (accepted.consumed || refreshed.consumed) {
      navigate(`${location.pathname}${location.search}`, {
        replace: true,
        state: refreshed.nextState,
      });
    }
  }, [location.pathname, location.search, location.state, navigate]);

  if (!hasOrganizations) {
    return <Navigate to="/onboarding" replace />;
  }

  const safeFrom = resolveSafeRedirectPath(location.state?.from);
  const returnPath =
    safeFrom && !safeFrom.startsWith("/select-organization")
      ? safeFrom
      : "/workspace";

  function handleSelect(orgId) {
    const selected = selectOrganization(orgId);
    if (selected) {
      navigate(returnPath, { replace: true });
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Select an organization"
        action={
          <div className="flex flex-wrap items-center gap-2">
            {isPlatformAdmin && (
              <Button as={Link} to="/admin" variant="secondary" size="sm">
                <FiShield className="h-4 w-4" aria-hidden="true" />
                Open Control Plane
              </Button>
            )}
            <Button as={Link} to="/onboarding" variant="secondary" size="sm">
              <FiCompass className="h-4 w-4" aria-hidden="true" />
              Join or request workspace
            </Button>
          </div>
        }
      />

      {notice && (
        <GlobalNoticeBanner
          variant="success"
          message={notice}
          onDismiss={() => setNotice("")}
        />
      )}

      <section aria-label="Available organizations" className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {organizations.map((org) => {
          const isSelected = activeOrganizationId === String(org.id);
          const suspensionDetail = suspendedOrganizations[String(org.id)];

          return (
            <button
              key={org.id}
              type="button"
              aria-pressed={isSelected}
              onClick={() => handleSelect(org.id)}
              className={`group surface-card p-5 text-left transition-[border-color,box-shadow,background-color] duration-150 hover:border-brand-border hover:shadow-[var(--shadow-sm)] ${
                isSelected ? "border-brand ring-2 ring-brand/15 bg-brand-soft/20" : ""
              }`}
            >
              <span className="flex items-center justify-between gap-3">
                <span className="flex items-center gap-3.5 min-w-0">
                  <span
                    className={`h-10 w-10 rounded-lg font-display text-sm font-bold flex items-center justify-center shrink-0 ${
                      suspensionDetail
                        ? "bg-warning-bg border border-warning-border text-warning-text"
                        : isSelected
                          ? "bg-brand text-white"
                          : "bg-brand-soft border border-brand-border text-brand"
                    }`}
                    aria-hidden="true"
                  >
                    {suspensionDetail ? (
                      <FiAlertTriangle className="h-4 w-4" />
                    ) : (
                      getOrgMonogram(org.name)
                    )}
                  </span>
                  <span className="min-w-0 block">
                    <span className="block font-display text-base font-bold text-ink group-hover:text-brand transition-colors truncate">
                      {org.name}
                    </span>
                    <span className="mt-1 flex flex-wrap items-center gap-2 text-xs text-ink-muted">
                      <RoleBadge role={org.role} size="xs" />
                      {isSelected && (
                        <span className="font-semibold text-brand">Active</span>
                      )}
                      {suspensionDetail && <Badge variant="warning" dot>Suspended</Badge>}
                    </span>
                  </span>
                </span>

                <span
                  className={`h-8 w-8 rounded-lg flex items-center justify-center shrink-0 transition-colors ${
                    isSelected
                      ? "bg-brand-soft text-brand"
                      : "text-ink-muted group-hover:bg-surface-subtle group-hover:text-ink"
                  }`}
                  aria-hidden="true"
                >
                  {isSelected ? (
                    <FiCheck className="h-4 w-4" />
                  ) : (
                    <FiArrowRight className="h-4 w-4 group-hover:translate-x-0.5 transition-transform duration-150" />
                  )}
                </span>
              </span>
              <span className="sr-only">
                {isSelected ? "Currently selected workspace." : "Open this workspace."}
              </span>
            </button>
          );
        })}
      </section>
    </div>
  );
}
