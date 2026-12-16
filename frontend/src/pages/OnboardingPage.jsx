import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { FiArrowRight, FiCheckCircle, FiKey } from "react-icons/fi";
import { extractApiError } from "../api/errorMessage.js";
import { getOrganizationQuota } from "../api/organizationsApi.js";
import GlobalNoticeBanner from "../components/feedback/GlobalNoticeBanner.jsx";
import CreateOrganizationFormCard from "../components/onboarding/CreateOrganizationFormCard.jsx";
import Button from "../components/ui/Button.jsx";
import Field from "../components/ui/Field.jsx";
import Input from "../components/ui/Input.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import RoleBadge from "../components/ui/RoleBadge.jsx";
import { consumeOneTimeLocationFlag } from "../context/authValidation.js";
import { validateInvitationToken } from "../context/invitationLogic.js";
import { deriveOrganizationQuotaSummary } from "../context/onboardingLogic.js";
import { useAuth } from "../hooks/useAuth.js";
import { useOrganization } from "../hooks/useOrganization.js";

export default function OnboardingPage() {
  const { user, isPlatformAdmin, refreshUser } = useAuth();
  const {
    organizations,
    hasOrganizations,
    activeOrganization,
    selectOrganization,
  } = useOrganization();
  const location = useLocation();
  const navigate = useNavigate();

  const [quota, setQuota] = useState(null);
  const [quotaError, setQuotaError] = useState("");
  const [statusNotice, setStatusNotice] = useState(
    location.state?.registrationSuccess
      ? "Your account has been created. Create a new organization or accept an invitation to begin screening candidates."
      : "",
  );
  const [inviteToken, setInviteToken] = useState("");
  const [inviteError, setInviteError] = useState("");

  const inviteInputRef = useRef(null);

  // Strip the one-time registrationSuccess flag from browser history state after
  // initial mount so page reloads or revisits never show the welcome banner again.
  useEffect(() => {
    const { consumed, nextState } = consumeOneTimeLocationFlag(
      location.state,
      "registrationSuccess",
    );
    if (consumed) {
      navigate(`${location.pathname}${location.search}`, {
        replace: true,
        state: nextState,
      });
    }
  }, [location.pathname, location.search, location.state, navigate]);

  const reloadQuota = useCallback(async () => {
    try {
      const data = await getOrganizationQuota();
      setQuota(data);
      setQuotaError("");
    } catch (error) {
      const parsed = extractApiError(
        error,
        "Unable to load your organization quota right now.",
      );
      setQuotaError(parsed.message);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;

    getOrganizationQuota()
      .then((data) => {
        if (cancelled) return;
        setQuota(data);
        setQuotaError("");
      })
      .catch((error) => {
        if (cancelled) return;
        const parsed = extractApiError(
          error,
          "Unable to load your organization quota right now.",
        );
        setQuotaError(parsed.message);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  const quotaSummary = useMemo(
    () => deriveOrganizationQuotaSummary(quota, organizations, isPlatformAdmin),
    [quota, organizations, isPlatformAdmin],
  );

  async function handleOrganizationCreated(created) {
    toast.success(`Organization "${created.name}" created.`);
    const freshProfile = await refreshUser();
    const updatedOrgs = Array.isArray(freshProfile?.organizations)
      ? freshProfile.organizations
      : [created];
    const selected = selectOrganization(created.id, updatedOrgs);
    if (selected) {
      navigate("/workspace", { replace: true });
    } else {
      navigate("/select-organization", {
        replace: true,
        state: { membershipRefreshed: true },
      });
    }
  }

  function handleContinueToInvitation(event) {
    event.preventDefault();
    setInviteError("");

    const validation = validateInvitationToken(inviteToken);
    if (!validation.valid) {
      setInviteError(validation.error);
      inviteInputRef.current?.focus();
      return;
    }

    const tokenToPass = validation.token;
    setInviteToken("");
    navigate("/invitations/accept", {
      state: { invitationToken: tokenToPass },
    });
  }

  const quotaCaption = quotaSummary.isExempt
    ? "No limit"
    : quotaSummary.canCreate
      ? `${quotaSummary.ownedCount} / ${quotaSummary.maxOwned} owned`
      : "Limit reached";

  return (
    <div className="space-y-6">
      <PageHeader
        title="Organization onboarding"
        badge={
          <RoleBadge
            role="onboarding"
            size="sm"
          />
        }
        action={
          hasOrganizations ? (
            <Button
              as={Link}
              to={activeOrganization ? "/workspace" : "/select-organization"}
            >
              {activeOrganization ? "Open active workspace" : "Select an organization"}
            </Button>
          ) : null
        }
      />

      {statusNotice && (
        <GlobalNoticeBanner
          variant="success"
          message={statusNotice}
          onDismiss={() => setStatusNotice("")}
        />
      )}

      {/* Compact Verified Account Identity Strip */}
      <section
        className="surface-card px-5 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs"
        aria-labelledby="account-summary-heading"
      >
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 min-w-0">
          <span id="account-summary-heading" className="sr-only">
            Verified account summary
          </span>
          <span className="inline-flex items-center gap-1.5 font-semibold text-ink">
            <FiCheckCircle className="h-4 w-4 text-brand shrink-0" aria-hidden="true" />
            <span className="wrap-anywhere">{user?.email}</span>
          </span>
          <span className="text-line-strong" aria-hidden="true">·</span>
          <span className="text-ink-secondary">
            {user?.is_active ? "Active account" : "Inactive account"}
          </span>
          <span className="text-line-strong" aria-hidden="true">·</span>
          <span className="text-ink-secondary tabular-nums">
            <strong className="font-semibold text-ink">{organizations.length}</strong>{" "}
            {organizations.length === 1 ? "workspace membership" : "workspace memberships"}
          </span>
        </div>
      </section>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 items-start">
        <div className="space-y-2 min-w-0">
          <div className="flex items-center justify-between gap-2 px-1">
            <span className="text-[11px] font-mono font-semibold uppercase tracking-wider text-ink-muted">
              Path 1 · Create a workspace
            </span>
            <span
              className={`text-[11px] font-medium tabular-nums ${
                !quotaSummary.canCreate ? "text-warning-text" : "text-ink-muted"
              }`}
            >
              {quotaCaption}
            </span>
          </div>
          <CreateOrganizationFormCard
            quotaSummary={quotaSummary}
            quotaError={quotaError}
            onCreated={handleOrganizationCreated}
            onQuotaRefresh={reloadQuota}
          />
        </div>

        <div className="space-y-2 min-w-0">
          <div className="flex items-center justify-between gap-2 px-1">
            <span className="text-[11px] font-mono font-semibold uppercase tracking-wider text-ink-muted">
              Path 2 · Join an existing team
            </span>
            <span className="text-[11px] text-ink-muted">
              Token required
            </span>
          </div>
          <section
            className="surface-card p-6 min-w-0 flex flex-col justify-between"
            aria-labelledby="accept-invite-heading"
          >
            <div className="min-w-0">
              <div className="h-9 w-9 rounded-lg bg-brand-soft border border-brand-border text-brand flex items-center justify-center">
                <FiKey className="h-4 w-4" aria-hidden="true" />
              </div>
              <h2 id="accept-invite-heading" className="text-base font-semibold text-ink mt-4">
                Accept an organization invitation
              </h2>
              <p className="text-xs text-ink-muted mt-1">
                Paste an invitation token sent to{" "}
                <span className="font-medium text-ink wrap-anywhere">{user?.email}</span>.
              </p>

              <form onSubmit={handleContinueToInvitation} className="mt-5 space-y-4" noValidate>
                <Field
                  id="onboarding-invite-token"
                  label="Invitation token"
                  required
                  error={inviteError}
                >
                  <Input
                    ref={inviteInputRef}
                    id="onboarding-invite-token"
                    name="invitation_token"
                    type="password"
                    autoComplete="off"
                    autoCapitalize="none"
                    spellCheck={false}
                    invalid={Boolean(inviteError)}
                    aria-describedby={inviteError ? "onboarding-invite-token-error" : undefined}
                    value={inviteToken}
                    onChange={(e) => {
                      setInviteToken(e.target.value);
                      if (inviteError) setInviteError("");
                    }}
                    placeholder="Paste your invitation token"
                  />
                </Field>

                <div className="flex flex-wrap items-center gap-3">
                  <Button type="submit" variant="secondary">
                    <span>Review invitation</span>
                    <FiArrowRight className="h-4 w-4" aria-hidden="true" />
                  </Button>
                  <Link
                    to="/invitations/accept"
                    className="inline-flex items-center min-h-10 text-xs font-semibold text-brand hover:text-brand-hover underline underline-offset-2"
                  >
                    Open invitation page
                  </Link>
                </div>
              </form>
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
