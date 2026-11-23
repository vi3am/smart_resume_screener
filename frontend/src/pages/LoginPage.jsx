import { useEffect, useRef, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { FiArrowRight, FiEye, FiEyeOff, FiLock, FiMail } from "react-icons/fi";
import { extractApiError } from "../api/errorMessage.js";
import FullPageLoader from "../components/feedback/FullPageLoader.jsx";
import GlobalNoticeBanner from "../components/feedback/GlobalNoticeBanner.jsx";
import AuthSplitLayout from "../components/layout/AuthSplitLayout.jsx";
import Button from "../components/ui/Button.jsx";
import Field from "../components/ui/Field.jsx";
import Input from "../components/ui/Input.jsx";
import {
  resolvePostAuthDestination,
  shouldRedirectAuthenticatedAuthRoute,
  validateLoginFields,
} from "../context/authValidation.js";
import { readSavedOrganizationId } from "../context/organizationUtils.js";
import { useAuth } from "../hooks/useAuth.js";

export default function LoginPage() {
  const { user, isAuthenticated, isBootstrapping, login, authNotice, clearAuthNotice } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});
  const [submitting, setSubmitting] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();

  const emailRef = useRef(null);
  const passwordRef = useRef(null);
  const errorSummaryRef = useRef(null);

  const fromLocation = location.state?.from;
  const pendingInvitationToken = location.state?.invitationToken || null;
  const isInvitationFlow = Boolean(
    pendingInvitationToken || fromLocation?.pathname?.startsWith("/invitations"),
  );
  const preservedAuthState = location.state
    ? {
        from: fromLocation,
        invitationToken: pendingInvitationToken || undefined,
      }
    : undefined;

  useEffect(() => {
    document.title = "Sign in — Smart Resume Screener";
  }, []);

  if (isBootstrapping) {
    return <FullPageLoader label="Checking your session..." />;
  }

  if (shouldRedirectAuthenticatedAuthRoute({ isAuthenticated, submitting })) {
    const destination = resolvePostAuthDestination(
      user,
      fromLocation,
      readSavedOrganizationId(),
    );
    return (
      <Navigate
        to={destination}
        replace
        state={pendingInvitationToken ? { invitationToken: pendingInvitationToken } : undefined}
      />
    );
  }

  function focusFirstInvalid(errors) {
    if (errors.email) {
      emailRef.current?.focus();
    } else if (errors.password) {
      passwordRef.current?.focus();
    } else {
      window.requestAnimationFrame(() => {
        errorSummaryRef.current?.focus();
      });
    }
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setErrorMessage("");
    setFieldErrors({});
    clearAuthNotice();

    const validation = validateLoginFields({ email, password });
    if (!validation.valid) {
      setFieldErrors(validation.fieldErrors);
      setErrorMessage(validation.summaryMessage);
      focusFirstInvalid(validation.fieldErrors);
      return;
    }

    setSubmitting(true);
    try {
      const profile = await login({ email: email.trim(), password });
      const destination = resolvePostAuthDestination(
        profile,
        fromLocation,
        readSavedOrganizationId(),
      );
      navigate(destination, {
        replace: true,
        state: pendingInvitationToken ? { invitationToken: pendingInvitationToken } : undefined,
      });
    } catch (error) {
      const parsed = extractApiError(error, "Unable to sign in. Check your credentials.");
      setErrorMessage(parsed.message);
      setFieldErrors(parsed.fieldErrors);
      setSubmitting(false);
      focusFirstInvalid(parsed.fieldErrors);
    }
  }

  return (
    <AuthSplitLayout
      topLinkTo="/register"
      topLinkState={preservedAuthState}
      topLinkLabel="Create account"
      footerText="Protected workspace access for authorized recruiting teams."
    >
      <div className="rounded-3xl bg-white/95 backdrop-blur-sm border border-line shadow-[0_24px_60px_-20px_rgba(17,17,17,0.09)] p-7 sm:p-10">
        <div className="mb-7 text-center">
          <h1 className="text-[28px] sm:text-[32px] font-medium text-ink tracking-[-0.035em] leading-[1.08]">
            <span className="block text-[#9a9a9a] font-normal">Welcome back,</span>
            Sign in.
          </h1>
          <p className="text-xs sm:text-sm text-[#7b7b7b] mt-2.5 max-w-xs mx-auto leading-relaxed">
            Enter your details to access your hiring workspace.
          </p>
        </div>

        <div className="space-y-3 mb-5 empty:mb-0">
          {isInvitationFlow && (
            <GlobalNoticeBanner
              variant="info"
              message="Sign in with the email address that received your invitation to review and accept it."
            />
          )}
          {authNotice && (
            <GlobalNoticeBanner
              variant="warning"
              message={authNotice}
              onDismiss={clearAuthNotice}
            />
          )}
          {errorMessage && (
            <GlobalNoticeBanner
              ref={errorSummaryRef}
              id="login-error-summary"
              tabIndex={-1}
              variant="error"
              message={errorMessage}
            />
          )}
        </div>

        <form onSubmit={handleSubmit} className="space-y-4" noValidate>
          <Field
            id="login-email"
            label="Work email"
            required
            error={fieldErrors.email}
          >
            <Input
              ref={emailRef}
              id="login-email"
              name="email"
              type="email"
              autoComplete="email"
              autoCapitalize="none"
              spellCheck={false}
              required
              leadingIcon={FiMail}
              invalid={Boolean(fieldErrors.email)}
              aria-describedby={fieldErrors.email ? "login-email-error" : undefined}
              value={email}
              onChange={(e) => {
                setEmail(e.target.value);
                if (fieldErrors.email) {
                  setFieldErrors((prev) => ({ ...prev, email: undefined }));
                }
              }}
              placeholder="recruiter@company.com"
            />
          </Field>

          <Field
            id="login-password"
            label="Password"
            required
            error={fieldErrors.password}
          >
            <Input
              ref={passwordRef}
              id="login-password"
              name="password"
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
              required
              minLength={8}
              leadingIcon={FiLock}
              invalid={Boolean(fieldErrors.password)}
              aria-describedby={fieldErrors.password ? "login-password-error" : undefined}
              value={password}
              onChange={(e) => {
                setPassword(e.target.value);
                if (fieldErrors.password) {
                  setFieldErrors((prev) => ({ ...prev, password: undefined }));
                }
              }}
              placeholder="Enter your password"
              trailingAction={
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  aria-pressed={showPassword}
                  className="min-h-8.5 min-w-8.5 inline-flex items-center justify-center rounded-md text-ink-muted hover:text-ink hover:bg-surface-subtle transition-colors"
                >
                  {showPassword ? (
                    <FiEyeOff className="h-4 w-4" aria-hidden="true" />
                  ) : (
                    <FiEye className="h-4 w-4" aria-hidden="true" />
                  )}
                </button>
              }
            />
          </Field>

          <div className="kd-glow-wrap w-full mt-2">
            <Button
              type="submit"
              size="lg"
              loading={submitting}
              loadingLabel="Signing in..."
              className="w-full"
            >
              <span>Sign in</span>
              <FiArrowRight className="h-4 w-4" aria-hidden="true" />
            </Button>
          </div>
        </form>

        <p className="mt-6 pt-5 border-t border-line text-center text-xs text-ink-muted">
          New to Smart Resume Screener?{" "}
          <Link
            to="/register"
            state={preservedAuthState}
            className="font-semibold text-ink hover:text-ink-secondary underline underline-offset-2"
          >
            Create an account
          </Link>
        </p>
      </div>
    </AuthSplitLayout>
  );
}
