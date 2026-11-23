import { useEffect, useRef, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { FiArrowRight, FiEye, FiEyeOff, FiLock, FiMail, FiUser } from "react-icons/fi";
import { extractApiError } from "../api/errorMessage.js";
import FullPageLoader from "../components/feedback/FullPageLoader.jsx";
import GlobalNoticeBanner from "../components/feedback/GlobalNoticeBanner.jsx";
import AuthSplitLayout from "../components/layout/AuthSplitLayout.jsx";
import Button from "../components/ui/Button.jsx";
import Field from "../components/ui/Field.jsx";
import Input from "../components/ui/Input.jsx";
import {
  buildPostRegisterNavigationState,
  resolvePostAuthDestination,
  shouldRedirectAuthenticatedAuthRoute,
  validateRegistrationFields,
} from "../context/authValidation.js";
import { readSavedOrganizationId } from "../context/organizationUtils.js";
import { useAuth } from "../hooks/useAuth.js";

export default function RegisterPage() {
  const { user, isAuthenticated, isBootstrapping, register } = useAuth();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});
  const [submitting, setSubmitting] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();

  const nameRef = useRef(null);
  const emailRef = useRef(null);
  const passwordRef = useRef(null);
  const confirmPasswordRef = useRef(null);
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
    document.title = "Create account — Smart Resume Screener";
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
    if (errors.full_name) {
      nameRef.current?.focus();
    } else if (errors.email) {
      emailRef.current?.focus();
    } else if (errors.password) {
      passwordRef.current?.focus();
    } else if (errors.confirmPassword) {
      confirmPasswordRef.current?.focus();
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

    const validation = validateRegistrationFields({
      email,
      password,
      confirmPassword,
    });
    if (!validation.valid) {
      setFieldErrors(validation.fieldErrors);
      setErrorMessage(validation.summaryMessage);
      focusFirstInvalid(validation.fieldErrors);
      return;
    }

    setSubmitting(true);
    try {
      const profile = await register({
        email: email.trim(),
        password,
        full_name: fullName.trim() || undefined,
      });
      const destination = resolvePostAuthDestination(
        profile,
        fromLocation,
        readSavedOrganizationId(),
      );
      navigate(destination, {
        replace: true,
        state: buildPostRegisterNavigationState({ pendingInvitationToken }),
      });
    } catch (error) {
      const parsed = extractApiError(error, "Unable to create account.");
      setErrorMessage(parsed.message);
      setFieldErrors(parsed.fieldErrors);
      setSubmitting(false);
      focusFirstInvalid(parsed.fieldErrors);
    }
  }

  const passwordDescribedBy = fieldErrors.password
    ? "register-password-help register-password-error"
    : "register-password-help";

  return (
    <AuthSplitLayout
      topLinkTo="/login"
      topLinkState={preservedAuthState}
      topLinkLabel="Sign in"
      footerText="Organization membership is granted via invitation or approved request."
    >
      <div className="rounded-3xl bg-white/95 backdrop-blur-sm border border-line shadow-[0_24px_60px_-20px_rgba(17,17,17,0.09)] p-7 sm:p-10">
        <div className="mb-6 text-center">
          <h1 className="text-[28px] sm:text-[32px] font-medium text-ink tracking-[-0.035em] leading-[1.08]">
            <span className="block text-[#9a9a9a] font-normal">Join your team,</span>
            Create account.
          </h1>
          <p className="text-xs sm:text-sm text-[#7b7b7b] mt-2.5 max-w-xs mx-auto leading-relaxed">
            Register your recruiter account to join an organization or request a new workspace.
          </p>
        </div>

        <div className="space-y-3 mb-5 empty:mb-0">
          {isInvitationFlow && (
            <GlobalNoticeBanner
              variant="info"
              message="Create an account using the email address that received your invitation to review and accept it."
            />
          )}
          {errorMessage && (
            <GlobalNoticeBanner
              ref={errorSummaryRef}
              id="register-error-summary"
              tabIndex={-1}
              variant="error"
              message={errorMessage}
            />
          )}
        </div>

        <form onSubmit={handleSubmit} className="space-y-4" noValidate>
          <Field
            id="register-name"
            label="Full name"
            optional
            error={fieldErrors.full_name}
          >
            <Input
              ref={nameRef}
              id="register-name"
              name="full_name"
              type="text"
              autoComplete="name"
              leadingIcon={FiUser}
              invalid={Boolean(fieldErrors.full_name)}
              aria-describedby={fieldErrors.full_name ? "register-name-error" : undefined}
              value={fullName}
              onChange={(e) => {
                setFullName(e.target.value);
                if (fieldErrors.full_name) {
                  setFieldErrors((prev) => ({ ...prev, full_name: undefined }));
                }
              }}
              placeholder="Alex Rivera"
            />
          </Field>

          <Field
            id="register-email"
            label="Work email"
            required
            error={fieldErrors.email}
          >
            <Input
              ref={emailRef}
              id="register-email"
              name="email"
              type="email"
              autoComplete="email"
              autoCapitalize="none"
              spellCheck={false}
              required
              leadingIcon={FiMail}
              invalid={Boolean(fieldErrors.email)}
              aria-describedby={fieldErrors.email ? "register-email-error" : undefined}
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
            id="register-password"
            label="Password"
            required
            helpText="Use 8–72 characters."
            error={fieldErrors.password}
          >
            <Input
              ref={passwordRef}
              id="register-password"
              name="password"
              type={showPassword ? "text" : "password"}
              autoComplete="new-password"
              required
              minLength={8}
              leadingIcon={FiLock}
              invalid={Boolean(fieldErrors.password)}
              aria-describedby={passwordDescribedBy}
              value={password}
              onChange={(e) => {
                setPassword(e.target.value);
                if (fieldErrors.password) {
                  setFieldErrors((prev) => ({ ...prev, password: undefined }));
                }
              }}
              placeholder="Minimum 8 characters"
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

          <Field
            id="register-confirm-password"
            label="Confirm password"
            required
            error={fieldErrors.confirmPassword}
          >
            <Input
              ref={confirmPasswordRef}
              id="register-confirm-password"
              name="confirm_password"
              type={showConfirmPassword ? "text" : "password"}
              autoComplete="new-password"
              required
              minLength={8}
              leadingIcon={FiLock}
              invalid={Boolean(fieldErrors.confirmPassword)}
              aria-describedby={
                fieldErrors.confirmPassword ? "register-confirm-password-error" : undefined
              }
              value={confirmPassword}
              onChange={(e) => {
                setConfirmPassword(e.target.value);
                if (fieldErrors.confirmPassword) {
                  setFieldErrors((prev) => ({ ...prev, confirmPassword: undefined }));
                }
              }}
              placeholder="Re-enter your password"
              trailingAction={
                <button
                  type="button"
                  onClick={() => setShowConfirmPassword((prev) => !prev)}
                  aria-label={
                    showConfirmPassword ? "Hide confirm password" : "Show confirm password"
                  }
                  aria-pressed={showConfirmPassword}
                  className="min-h-8.5 min-w-8.5 inline-flex items-center justify-center rounded-md text-ink-muted hover:text-ink hover:bg-surface-subtle transition-colors"
                >
                  {showConfirmPassword ? (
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
              loadingLabel="Creating account..."
              className="w-full"
            >
              <span>Create account</span>
              <FiArrowRight className="h-4 w-4" aria-hidden="true" />
            </Button>
          </div>
        </form>

        <p className="mt-6 pt-5 border-t border-line text-center text-xs text-ink-muted">
          Already have an account?{" "}
          <Link
            to="/login"
            state={preservedAuthState}
            className="font-semibold text-ink hover:text-ink-secondary underline underline-offset-2"
          >
            Sign in
          </Link>
        </p>
      </div>
    </AuthSplitLayout>
  );
}
