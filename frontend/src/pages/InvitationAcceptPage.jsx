import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  FiArrowRight,
  FiBriefcase,
  FiCheckCircle,
  FiEye,
  FiEyeOff,
  FiKey,
  FiLogOut,
  FiRefreshCw,
} from "react-icons/fi";
import { acceptInvitation, previewInvitation } from "../api/invitationsApi.js";
import FullPageLoader from "../components/feedback/FullPageLoader.jsx";
import GlobalNoticeBanner from "../components/feedback/GlobalNoticeBanner.jsx";
import AppShell from "../components/layout/AppShell.jsx";
import Badge from "../components/ui/Badge.jsx";
import BrandMark from "../components/ui/BrandMark.jsx";
import Button from "../components/ui/Button.jsx";
import Field from "../components/ui/Field.jsx";
import Input from "../components/ui/Input.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import Skeleton from "../components/ui/Skeleton.jsx";
import {
  classifyInvitationError,
  normalizeInvitationToken,
  resolvePostInvitationDestination,
  validateInvitationToken,
} from "../context/invitationLogic.js";
import { useAuth } from "../hooks/useAuth.js";

function formatExpiry(isoString) {
  if (!isoString) return "Not specified";
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) return "Not specified";
  return parsed.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function InvitationAcceptPage() {
  const { user, isAuthenticated, isBootstrapping, logout, refreshUser } = useAuth();
  const { token: paramToken } = useParams();
  const [searchParams] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();

  const queryToken = searchParams.get("token");
  const routeToken = normalizeInvitationToken(
    location.state?.invitationToken || paramToken || queryToken || "",
  );

  const [tokenOverride, setTokenOverride] = useState(null);
  const activeToken = tokenOverride !== null ? tokenOverride : routeToken;
  const [manualToken, setManualToken] = useState("");
  const [showManualToken, setShowManualToken] = useState(false);
  const [manualError, setManualError] = useState("");

  const [previewState, setPreviewState] = useState({
    token: "",
    nonce: 0,
    data: null,
    error: null,
  });
  const [previewNonce, setPreviewNonce] = useState(0);
  const [acceptError, setAcceptError] = useState(null);
  const [accepting, setAccepting] = useState(false);
  const [switchingAccount, setSwitchingAccount] = useState(false);

  const acceptLockRef = useRef(false);
  const manualInputRef = useRef(null);

  const tokenCheck = activeToken ? validateInvitationToken(activeToken) : null;
  const validToken = tokenCheck?.valid ? tokenCheck.token : "";

  useEffect(() => {
    document.title = "Organization invitation — Smart Resume Screener";
  }, []);

  // Scrub invitation tokens from URL params/query strings into in-memory navigation state
  // so tokens are not left exposed in the browser address bar or history.
  useEffect(() => {
    if (paramToken || queryToken) {
      const normalized = normalizeInvitationToken(paramToken || queryToken);
      navigate("/invitations/accept", {
        replace: true,
        state: normalized ? { invitationToken: normalized } : undefined,
      });
    }
  }, [paramToken, queryToken, navigate]);

  useEffect(() => {
    if (isBootstrapping || !isAuthenticated || !validToken) return undefined;

    let cancelled = false;
    previewInvitation(validToken)
      .then((data) => {
        if (cancelled) return;
        setPreviewState({ token: validToken, nonce: previewNonce, data, error: null });
      })
      .catch((error) => {
        if (cancelled) return;
        setPreviewState({
          token: validToken,
          nonce: previewNonce,
          data: null,
          error: classifyInvitationError(error),
        });
      });

    return () => {
      cancelled = true;
    };
  }, [isBootstrapping, isAuthenticated, validToken, previewNonce]);

  const previewResolved =
    Boolean(validToken)
    && previewState.token === validToken
    && previewState.nonce === previewNonce;
  const loadingPreview = Boolean(isAuthenticated && validToken && !previewResolved);
  const preview = previewResolved ? previewState.data : null;
  const errorInfo = acceptError
    ?? (tokenCheck && !tokenCheck.valid
      ? { code: "MALFORMED_TOKEN", message: tokenCheck.error }
      : previewResolved
        ? previewState.error
        : null);

  if (isBootstrapping) {
    return <FullPageLoader label="Checking your session..." />;
  }

  function handleManualSubmit(event) {
    event.preventDefault();
    setManualError("");

    const check = validateInvitationToken(manualToken);
    if (!check.valid) {
      setManualError(check.error);
      manualInputRef.current?.focus();
      return;
    }

    setTokenOverride(check.token);
    setManualToken("");
    setAcceptError(null);
    setPreviewNonce((prev) => prev + 1);
  }

  function handleResetToken() {
    setTokenOverride("");
    setAcceptError(null);
    setManualError("");
    navigate("/invitations/accept", { replace: true, state: null });
  }

  async function handleAccept() {
    if (acceptLockRef.current || accepting || !validToken || !preview?.valid) return;

    acceptLockRef.current = true;
    setAccepting(true);
    setAcceptError(null);
    try {
      await acceptInvitation(validToken);
      const freshProfile = await refreshUser();
      const memberships = Array.isArray(freshProfile?.organizations)
        ? freshProfile.organizations
        : [];
      const destination = resolvePostInvitationDestination(memberships);
      setTokenOverride("");
      navigate(destination, {
        replace: true,
        state: {
          invitationAccepted: {
            organizationName: preview.organization_name,
            role: preview.role,
          },
        },
      });
    } catch (error) {
      setAcceptError(classifyInvitationError(error));
    } finally {
      acceptLockRef.current = false;
      setAccepting(false);
    }
  }

  async function handleSwitchAccount() {
    setSwitchingAccount(true);
    try {
      await logout();
      navigate("/login", {
        replace: true,
        state: {
          from: { pathname: "/invitations/accept" },
          invitationToken: validToken || undefined,
        },
      });
    } finally {
      setSwitchingAccount(false);
    }
  }

  const authRedirectState = {
    from: { pathname: "/invitations/accept" },
    invitationToken: validToken || undefined,
  };

  function renderTokenEntryCard(subtitle, headingAs = "h2") {
    const HeadingTag = headingAs;
    return (
      <section className="surface-card p-6 sm:p-8 max-w-xl" aria-labelledby="enter-token-heading">
        <div className="h-9 w-9 rounded-lg bg-brand-soft border border-brand-border text-brand flex items-center justify-center">
          <FiKey className="h-4 w-4" aria-hidden="true" />
        </div>
        <HeadingTag id="enter-token-heading" className="text-lg font-semibold text-ink mt-4">
          Enter your invitation token
        </HeadingTag>
        <p className="text-sm text-ink-muted mt-1.5 leading-relaxed">{subtitle}</p>

        <form onSubmit={handleManualSubmit} className="mt-5 space-y-4" noValidate>
          <Field
            id="invitation-token-input"
            label="Invitation token"
            required
            error={manualError}
          >
            <Input
              ref={manualInputRef}
              id="invitation-token-input"
              name="invitation_token"
              type={showManualToken ? "text" : "password"}
              autoComplete="off"
              autoCapitalize="none"
              spellCheck={false}
              invalid={Boolean(manualError)}
              aria-describedby={manualError ? "invitation-token-input-error" : undefined}
              value={manualToken}
              onChange={(e) => {
                setManualToken(e.target.value);
                if (manualError) setManualError("");
              }}
              placeholder="Paste the invitation token you received"
              trailingAction={
                <button
                  type="button"
                  onClick={() => setShowManualToken((prev) => !prev)}
                  aria-label={showManualToken ? "Hide invitation token" : "Show invitation token"}
                  aria-pressed={showManualToken}
                  className="min-h-9 min-w-9 inline-flex items-center justify-center rounded-md text-ink-muted hover:text-ink hover:bg-surface-subtle transition-colors"
                >
                  {showManualToken ? (
                    <FiEyeOff className="h-4 w-4" aria-hidden="true" />
                  ) : (
                    <FiEye className="h-4 w-4" aria-hidden="true" />
                  )}
                </button>
              }
            />
          </Field>

          <Button type="submit">
            <span>Continue</span>
            <FiArrowRight className="h-4 w-4" aria-hidden="true" />
          </Button>
        </form>
      </section>
    );
  }

  // Unauthenticated visitor flow:
  // Backend requires authentication before previewing invitation details, so do not
  // fabricate organization/email/role data; preserve token safely in router state.
  if (!isAuthenticated) {
    return (
      <div className="min-h-dvh bg-canvas flex flex-col justify-between px-4 py-8 sm:px-6">
        <header className="w-full max-w-xl mx-auto flex items-center justify-between">
          <div className="inline-flex items-center gap-2.5">
            <BrandMark size="md" />
            <span className="font-display text-base font-bold text-ink tracking-tight">
              Smart Resume Screener
            </span>
          </div>
          <Link
            to="/login"
            state={authRedirectState}
            className="inline-flex items-center min-h-10 px-2 -mr-2 text-xs font-semibold text-brand hover:text-brand-hover transition-colors"
          >
            Sign in
          </Link>
        </header>

        <main id="main-content" tabIndex={-1} className="w-full max-w-xl mx-auto my-8 space-y-5 focus:outline-none">
          {!activeToken ? (
            renderTokenEntryCard(
              "Paste the invitation token shared by your organization administrator, then sign in or create an account with the invited email address.",
              "h1",
            )
          ) : !tokenCheck?.valid ? (
            <div className="space-y-4">
              <GlobalNoticeBanner variant="error" message={tokenCheck?.error} />
              {renderTokenEntryCard(
                "Check that you copied the complete invitation link or paste your invitation token below.",
                "h1",
              )}
            </div>
          ) : (
            <section className="surface-card p-6 sm:p-8" aria-labelledby="unauth-invite-heading">
              <div className="h-9 w-9 rounded-lg bg-brand-soft border border-brand-border text-brand flex items-center justify-center">
                <FiBriefcase className="h-4 w-4" aria-hidden="true" />
              </div>
              <h1 id="unauth-invite-heading" className="text-2xl font-bold text-ink mt-4">
                Organization invitation
              </h1>
              <p className="text-sm text-ink-secondary mt-2 leading-relaxed">
                For security, invitation details are shown only after you sign in with
                the email address that received this invitation. Your invitation will be
                ready to review immediately after authentication.
              </p>

              <div className="mt-6 flex flex-col sm:flex-row gap-3">
                <Button
                  as={Link}
                  to="/login"
                  state={authRedirectState}
                  size="lg"
                  className="flex-1"
                >
                  <span>Sign in to review invitation</span>
                  <FiArrowRight className="h-4 w-4" aria-hidden="true" />
                </Button>
                <Button
                  as={Link}
                  to="/register"
                  state={authRedirectState}
                  variant="secondary"
                  size="lg"
                  className="flex-1"
                >
                  Create account
                </Button>
              </div>

              <div className="mt-5 pt-4 border-t border-line flex items-center justify-between text-xs text-ink-muted">
                <span>Need to use a different invitation token?</span>
                <button
                  type="button"
                  onClick={handleResetToken}
                  className="font-semibold text-brand hover:text-brand-hover underline underline-offset-2"
                >
                  Enter another token
                </button>
              </div>
            </section>
          )}
        </main>

        <footer className="w-full max-w-xl mx-auto text-center text-xs text-ink-muted">
          Protected workspace access for authorized recruiting teams.
        </footer>
      </div>
    );
  }

  // Authenticated visitor flow inside AppShell
  return (
    <AppShell>
      <div className="space-y-6">
        <PageHeader
          title="Organization invitation"
          description="Review the invitation details below before joining the organization workspace."
          action={
            <Link
              to="/onboarding"
              className="inline-flex items-center min-h-10 text-sm font-medium text-brand hover:text-brand-hover underline underline-offset-2 shrink-0"
            >
              Back to onboarding
            </Link>
          }
        />

        {!activeToken ? (
          renderTokenEntryCard(
            `Signed in as ${user?.email}. Paste your invitation token to verify and preview the workspace invitation.`,
          )
        ) : (
          <section className="surface-card p-6 sm:p-8 max-w-2xl space-y-5">
            {loadingPreview && (
              <div className="space-y-4" role="status" aria-live="polite">
                <Skeleton className="h-6 w-1/2" />
                <Skeleton className="h-4 w-3/4" />
                <Skeleton className="h-24 w-full" />
                <span className="sr-only">Verifying invitation details...</span>
              </div>
            )}

            {!loadingPreview && errorInfo && (
              <div className="space-y-4">
                <GlobalNoticeBanner
                  variant="error"
                  title={
                    errorInfo.code === "EMAIL_MISMATCH"
                      ? "Account email does not match this invitation"
                      : errorInfo.code === "EMAIL_UNVERIFIED"
                        ? "Email verification required"
                        : "Unable to accept invitation"
                  }
                  message={errorInfo.message}
                />

                {errorInfo.code === "EMAIL_UNVERIFIED" && (
                  <p className="text-sm text-ink-secondary">
                    Sign in with a verified method (email OTP or Google) for{" "}
                    <span className="font-semibold text-ink">{user?.email}</span>, then return to accept this invitation.
                  </p>
                )}

                {errorInfo.code === "EMAIL_MISMATCH" && (
                  <p className="text-sm text-ink-secondary">
                    Currently signed in as{" "}
                    <span className="font-semibold text-ink">{user?.email}</span>.
                  </p>
                )}

                <div className="flex flex-wrap gap-3">
                  {errorInfo.code === "EMAIL_MISMATCH" && (
                    <Button
                      type="button"
                      loading={switchingAccount}
                      loadingLabel="Signing out..."
                      onClick={handleSwitchAccount}
                    >
                      {!switchingAccount && (
                        <FiLogOut className="h-4 w-4" aria-hidden="true" />
                      )}
                      Sign out and switch account
                    </Button>
                  )}

                  {errorInfo.code === "NETWORK_ERROR" && (
                    <Button
                      type="button"
                      onClick={() => {
                        setAcceptError(null);
                        setPreviewNonce((prev) => prev + 1);
                      }}
                    >
                      <FiRefreshCw className="h-4 w-4" aria-hidden="true" />
                      Try again
                    </Button>
                  )}

                  {(errorInfo.code === "ALREADY_MEMBER"
                    || errorInfo.code === "ALREADY_ACCEPTED") && (
                    <Button as={Link} to="/select-organization">
                      Open organizations
                    </Button>
                  )}

                  <Button type="button" variant="secondary" onClick={handleResetToken}>
                    Try another token
                  </Button>
                </div>
              </div>
            )}

            {!loadingPreview && preview && (
              <>
                <div className="flex items-start gap-3.5">
                  <span
                    className="h-11 w-11 rounded-lg bg-brand-soft border border-brand-border text-brand flex items-center justify-center shrink-0"
                    aria-hidden="true"
                  >
                    <FiBriefcase className="h-5 w-5" />
                  </span>
                  <div className="min-w-0">
                    <h2 className="text-lg font-bold text-ink break-words">
                      {preview.organization_name}
                    </h2>
                    <p className="text-sm text-ink-muted mt-0.5">
                      You have been invited to join this recruiting workspace.
                    </p>
                  </div>
                </div>

                {(!preview.valid || preview.organization_status === "suspended") && (
                  <GlobalNoticeBanner
                    variant="warning"
                    title="Organization is currently suspended"
                    message="This workspace is suspended and cannot accept new members right now. Contact the organization administrator for an update."
                  />
                )}

                <dl className="divide-y divide-line border border-line rounded-lg text-sm overflow-hidden">
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-1 sm:gap-4 px-4 py-3 bg-surface">
                    <dt className="text-xs font-semibold text-ink-muted">Organization</dt>
                    <dd className="sm:col-span-2 font-semibold text-ink">
                      {preview.organization_name}
                    </dd>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-1 sm:gap-4 px-4 py-3 bg-surface">
                    <dt className="text-xs font-semibold text-ink-muted">Invited email</dt>
                    <dd className="sm:col-span-2 text-ink break-words">{preview.email}</dd>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-1 sm:gap-4 px-4 py-3 bg-surface">
                    <dt className="text-xs font-semibold text-ink-muted">Assigned role</dt>
                    <dd className="sm:col-span-2">
                      <Badge variant="brand" className="capitalize">
                        {preview.role}
                      </Badge>
                    </dd>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-1 sm:gap-4 px-4 py-3 bg-surface">
                    <dt className="text-xs font-semibold text-ink-muted">Workspace status</dt>
                    <dd className="sm:col-span-2">
                      <Badge
                        variant={
                          preview.organization_status === "active" ? "success" : "warning"
                        }
                        className="capitalize"
                      >
                        {preview.organization_status}
                      </Badge>
                    </dd>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-1 sm:gap-4 px-4 py-3 bg-surface">
                    <dt className="text-xs font-semibold text-ink-muted">Expires</dt>
                    <dd className="sm:col-span-2 text-ink-secondary">
                      {formatExpiry(preview.expires_at)}
                    </dd>
                  </div>
                </dl>

                <div className="flex flex-wrap items-center gap-3 pt-1">
                  <Button
                    type="button"
                    size="lg"
                    disabled={!preview.valid || preview.organization_status !== "active"}
                    loading={accepting}
                    loadingLabel="Joining organization..."
                    onClick={handleAccept}
                  >
                    {!accepting && (
                      <FiCheckCircle className="h-4 w-4" aria-hidden="true" />
                    )}
                    Accept invitation
                  </Button>
                  <Button
                    type="button"
                    variant="secondary"
                    size="lg"
                    disabled={accepting}
                    onClick={handleResetToken}
                  >
                    Use a different token
                  </Button>
                </div>
              </>
            )}
          </section>
        )}
      </div>
    </AppShell>
  );
}
