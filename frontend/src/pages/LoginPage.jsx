import { useEffect, useRef, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { FiLock, FiMail } from "react-icons/fi";
import { extractApiError } from "../api/errorMessage.js";
import GoogleAuthButton from "../components/auth/GoogleAuthButton.jsx";
import OtpVerificationStep from "../components/auth/OtpVerificationStep.jsx";
import FullPageLoader from "../components/feedback/FullPageLoader.jsx";
import GlobalNoticeBanner from "../components/feedback/GlobalNoticeBanner.jsx";
import AuthSplitLayout from "../components/layout/AuthSplitLayout.jsx";
import Button from "../components/ui/Button.jsx";
import Field from "../components/ui/Field.jsx";
import Input from "../components/ui/Input.jsx";
import {
  consumeOneTimeLocationFlag,
  resolvePostAuthDestination,
  shouldRedirectAuthenticatedAuthRoute,
  validateEmailOnly,
  validateLoginFields,
  validateOtpCode,
} from "../context/authValidation.js";
import { readSavedOrganizationId } from "../context/organizationUtils.js";
import { useAuth } from "../hooks/useAuth.js";
import { handleHorizontalTabKeyDown } from "../utils/tabKeyboard.js";

export default function LoginPage() {
  const {
    user,
    isAuthenticated,
    isBootstrapping,
    login,
    verifyLoginOtp,
    resendLoginOtp,
    requestEmailOtp,
    verifyEmailOtp,
    loginWithGoogle,
    authNotice,
    clearAuthNotice,
  } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();

  const [authMode, setAuthMode] = useState("password");
  const [email, setEmail] = useState(() =>
    typeof location.state?.email === "string" ? location.state.email : "",
  );
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [passwordResetNotice, setPasswordResetNotice] = useState(() =>
    location.state?.passwordResetSuccess
      ? "Your password has been reset. Sign in with your new password."
      : "",
  );
  const [challengeStep, setChallengeStep] = useState(null);
  const [otpCode, setOtpCode] = useState("");
  const [otpError, setOtpError] = useState("");
  const [resendingOtp, setResendingOtp] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});
  const [submitting, setSubmitting] = useState(false);

  const emailRef = useRef(null);
  const passwordRef = useRef(null);
  const errorSummaryRef = useRef(null);

  const fromLocation = location.state?.from;
  const pendingInvitationToken = location.state?.invitationToken || null;
  const preservedAuthState = location.state
    ? {
        from: fromLocation,
        invitationToken: pendingInvitationToken || undefined,
      }
    : undefined;

  useEffect(() => {
    document.title = "Sign in — Smart Resume Screener";
  }, []);

  useEffect(() => {
    const { consumed, nextState } = consumeOneTimeLocationFlag(
      location.state,
      "passwordResetSuccess",
    );
    if (consumed) {
      navigate(`${location.pathname}${location.search}`, {
        replace: true,
        state: nextState,
      });
    }
  }, [location.pathname, location.search, location.state, navigate]);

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

  function completePostAuthNavigation(profile) {
    const destination = resolvePostAuthDestination(
      profile,
      fromLocation,
      readSavedOrganizationId(),
    );
    navigate(destination, {
      replace: true,
      state: pendingInvitationToken ? { invitationToken: pendingInvitationToken } : undefined,
    });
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

  function handleModeSwitch(nextMode) {
    if (nextMode === authMode) return;
    setAuthMode(nextMode);
    setChallengeStep(null);
    setOtpCode("");
    setOtpError("");
    setErrorMessage("");
    setFieldErrors({});
  }

  async function handleGoogleSuccess(code) {
    setErrorMessage("");
    setFieldErrors({});
    clearAuthNotice();
    setSubmitting(true);
    try {
      const result = await loginWithGoogle({ code });
      if (result?.requiresOtp) {
        const cooldown = result.cooldownSeconds ?? 60;
        setChallengeStep({
          kind: "login_2fa",
          challengeToken: result.challengeToken,
          maskedEmail: result.maskedEmail,
          cooldownSeconds: cooldown,
          cooldownUntil: Date.now() + cooldown * 1000,
        });
        setOtpCode("");
        setOtpError("");
        setSubmitting(false);
        return;
      }
      completePostAuthNavigation(result.profile);
    } catch (error) {
      const parsed = extractApiError(error, "Unable to sign in with Google.");
      setErrorMessage(parsed.message);
      setSubmitting(false);
    }
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setErrorMessage("");
    setFieldErrors({});
    clearAuthNotice();

    if (authMode === "password") {
      const validation = validateLoginFields({ email, password });
      if (!validation.valid) {
        setFieldErrors(validation.fieldErrors);
        setErrorMessage(validation.summaryMessage);
        focusFirstInvalid(validation.fieldErrors);
        return;
      }

      setSubmitting(true);
      try {
        const result = await login({ email: email.trim(), password });
        if (result?.requiresOtp) {
          setChallengeStep({
            kind: "login_2fa",
            challengeToken: result.challengeToken,
            maskedEmail: result.maskedEmail,
            cooldownSeconds: result.cooldownSeconds ?? 60,
            cooldownUntil: Date.now() + (result.cooldownSeconds ?? 60) * 1000,
          });
          setOtpCode("");
          setOtpError("");
          setSubmitting(false);
          return;
        }
        completePostAuthNavigation(result.profile);
      } catch (error) {
        const parsed = extractApiError(error, "Unable to sign in. Check your credentials.");
        setErrorMessage(parsed.message);
        setFieldErrors(parsed.fieldErrors);
        setSubmitting(false);
        focusFirstInvalid(parsed.fieldErrors);
      }
      return;
    }

    const emailCheck = validateEmailOnly({ email });
    if (!emailCheck.valid) {
      setFieldErrors(emailCheck.fieldErrors);
      setErrorMessage(emailCheck.summaryMessage);
      focusFirstInvalid(emailCheck.fieldErrors);
      return;
    }

    setSubmitting(true);
    try {
      const trimmedEmail = email.trim();
      const response = await requestEmailOtp({ email: trimmedEmail, purpose: "login" });
      const cooldown = response?.cooldown_seconds ?? 60;
      setChallengeStep({
        kind: "passwordless_login",
        email: trimmedEmail,
        notice: response?.message || "",
        cooldownSeconds: cooldown,
        cooldownUntil: Date.now() + cooldown * 1000,
      });
      setOtpCode("");
      setOtpError("");
    } catch (error) {
      const parsed = extractApiError(error, "Unable to send verification code.");
      setErrorMessage(parsed.message);
      setFieldErrors(parsed.fieldErrors);
      focusFirstInvalid(parsed.fieldErrors);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleOtpSubmit(event) {
    event.preventDefault();
    if (!challengeStep) return;

    setErrorMessage("");
    setOtpError("");

    const check = validateOtpCode(otpCode);
    if (!check.valid) {
      setOtpError(check.errorMessage);
      return;
    }

    setSubmitting(true);
    try {
      const profile =
        challengeStep.kind === "login_2fa"
          ? await verifyLoginOtp({
              challenge_token: challengeStep.challengeToken,
              code: check.cleanedCode,
            })
          : await verifyEmailOtp({
              email: challengeStep.email,
              code: check.cleanedCode,
              purpose: "login",
            });
      completePostAuthNavigation(profile);
    } catch (error) {
      const parsed = extractApiError(error, "Invalid or expired verification code.");
      setOtpError(parsed.message);
      setSubmitting(false);
    }
  }

  async function handleResendOtp() {
    if (!challengeStep || resendingOtp) return;
    setErrorMessage("");
    setOtpError("");
    setResendingOtp(true);
    try {
      if (challengeStep.kind === "login_2fa") {
        const refreshed = await resendLoginOtp(challengeStep.challengeToken);
        const cooldown = refreshed.cooldownSeconds ?? 60;
        setOtpCode("");
        setChallengeStep((prev) =>
          prev
            ? {
                ...prev,
                challengeToken: refreshed.challengeToken,
                cooldownSeconds: cooldown,
                cooldownUntil: Date.now() + cooldown * 1000,
              }
            : null,
        );
      } else {
        const response = await requestEmailOtp({
          email: challengeStep.email,
          purpose: "login",
        });
        const cooldown = response?.cooldown_seconds ?? 60;
        setOtpCode("");
        setChallengeStep((prev) =>
          prev
            ? {
                ...prev,
                notice: response?.message || prev.notice,
                cooldownSeconds: cooldown,
                cooldownUntil: Date.now() + cooldown * 1000,
              }
            : null,
        );
      }
    } catch (error) {
      const parsed = extractApiError(error, "Unable to resend verification code.");
      setOtpError(parsed.message);
    } finally {
      setResendingOtp(false);
    }
  }

  return (
    <AuthSplitLayout
      variant="login"
      topLinkTo="/register"
      topLinkState={preservedAuthState}
      topLinkLabel="Create account"
      footerText=""
    >
      <div>
        <div className="mb-6 text-center">
          <h1 className="text-[26px] sm:text-[28px] font-medium text-[#111111] tracking-[-0.035em] leading-[1.12]">
            {challengeStep ? (
              <>
                <span className="text-[#6b6b6b]">Verify</span> sign in
              </>
            ) : (
              <>
                <span className="text-[#6b6b6b]">Sign in</span> to Screener
              </>
            )}
          </h1>
          <p className="text-[13.5px] text-[#595959] mt-1.5 max-w-[290px] mx-auto leading-relaxed">
            {challengeStep
              ? "Enter your 6-digit code."
              : "Enter your credentials to open your workspace."}
          </p>
        </div>

        <div className="space-y-3 mb-5 empty:mb-0">
          {passwordResetNotice && (
            <GlobalNoticeBanner
              variant="success"
              title="Password updated"
              message={passwordResetNotice}
              onDismiss={() => setPasswordResetNotice("")}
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

        {challengeStep ? (
          <OtpVerificationStep
            key={challengeStep.kind}
            idPrefix="login"
            emailLabel={
              challengeStep.kind === "login_2fa"
                ? challengeStep.maskedEmail
                : challengeStep.email
            }
            title={
              challengeStep.kind === "login_2fa"
                ? "Two-factor verification required"
                : "One-time sign-in code sent"
            }
            description={
              challengeStep.kind === "login_2fa"
                ? `Enter the 6-digit code sent to ${challengeStep.maskedEmail} to finish signing in.`
                : challengeStep.notice
            }
            code={otpCode}
            onCodeChange={(digits) => {
              setOtpCode(digits);
              if (otpError) setOtpError("");
            }}
            error={otpError}
            submitting={submitting}
            resending={resendingOtp}
            cooldownSeconds={challengeStep.cooldownSeconds}
            cooldownUntil={challengeStep.cooldownUntil}
            onSubmit={handleOtpSubmit}
            onResend={handleResendOtp}
            onBack={() => {
              setChallengeStep(null);
              setOtpCode("");
              setOtpError("");
              setErrorMessage("");
            }}
            submitLabel="Verify & sign in"
            backLabel={
              challengeStep.kind === "login_2fa" ? "Back to sign in" : "Use a different email"
            }
          />
        ) : (
          <>
            <div
              role="tablist"
              aria-label="Email sign-in method"
              className="grid grid-cols-2 gap-1 rounded-full border border-[#e6e6e1] bg-[#f2f2ee] p-1 mb-5"
            >
              <button
                id="login-auth-tab-password"
                type="button"
                role="tab"
                aria-selected={authMode === "password"}
                aria-controls="login-auth-tabpanel"
                tabIndex={authMode === "password" ? 0 : -1}
                onClick={() => handleModeSwitch("password")}
                onKeyDown={(event) =>
                  handleHorizontalTabKeyDown(
                    event,
                    ["password", "otp"],
                    "password",
                    handleModeSwitch,
                    "login-auth-tab-",
                  )
                }
                className={`rounded-full px-3 py-1.5 text-xs font-medium transition-all ${
                  authMode === "password"
                    ? "bg-white text-[#111111] shadow-[0_1px_2px_rgba(17,17,17,0.06)]"
                    : "text-[#6b6b6b] hover:text-[#111111]"
                }`}
              >
                Password
              </button>
              <button
                id="login-auth-tab-otp"
                type="button"
                role="tab"
                aria-selected={authMode === "otp"}
                aria-controls="login-auth-tabpanel"
                tabIndex={authMode === "otp" ? 0 : -1}
                onClick={() => handleModeSwitch("otp")}
                onKeyDown={(event) =>
                  handleHorizontalTabKeyDown(
                    event,
                    ["password", "otp"],
                    "otp",
                    handleModeSwitch,
                    "login-auth-tab-",
                  )
                }
                className={`rounded-full px-3 py-1.5 text-xs font-medium transition-all ${
                  authMode === "otp"
                    ? "bg-white text-[#111111] shadow-[0_1px_2px_rgba(17,17,17,0.06)]"
                    : "text-[#6b6b6b] hover:text-[#111111]"
                }`}
              >
                Email OTP
              </button>
            </div>

            <div
              id="login-auth-tabpanel"
              role="tabpanel"
              aria-labelledby={`login-auth-tab-${authMode}`}
            >
              <form onSubmit={handleSubmit} className="space-y-3.5" noValidate>
              <Field
                id="login-email"
                label="Email"
                required
                error={fieldErrors.email}
              >
                <Input
                  ref={emailRef}
                  id="login-email"
                  name="email"
                  type="email"
                  rounded="default"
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
                  placeholder="Enter your work email"
                  className="min-h-11 rounded-[12px]! border-[#e2e2dc] bg-white hover:border-[#b5b5ae] shadow-none!"
                />
              </Field>

              {authMode === "password" && (
                <div className="space-y-1.5">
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
                    rounded="default"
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
                    placeholder="Password"
                    className="min-h-11 rounded-[12px]! border-[#e2e2dc] bg-white hover:border-[#b5b5ae] shadow-none! pr-16!"
                    trailingAction={
                      <button
                        type="button"
                        onClick={() => setShowPassword((prev) => !prev)}
                        aria-label={showPassword ? "Hide password" : "Show password"}
                        aria-pressed={showPassword}
                        className="px-2.5 py-1 rounded-md text-xs font-medium text-[#595959] hover:text-[#111111] transition-colors"
                      >
                        {showPassword ? "Hide" : "Show"}
                      </button>
                    }
                  />
                </Field>
                <div className="flex justify-end">
                  <Link
                    to="/forgot-password"
                    state={email.trim() ? { email: email.trim() } : undefined}
                    className="text-xs font-medium text-[#595959] hover:text-[#111111] hover:underline underline-offset-2 transition-colors"
                  >
                    Forgot password?
                  </Link>
                </div>
                </div>
              )}

              <div className="kd-glow-wrap flex! w-full mt-2">
                <Button
                  type="submit"
                  size="lg"
                  loading={submitting}
                  loadingLabel={authMode === "password" ? "Signing in..." : "Sending code..."}
                  className="min-h-11 w-full rounded-full! bg-[#111111]! hover:bg-black! active:bg-black! hover:-translate-y-px border-transparent! text-white! font-medium text-[13.5px] shadow-none!"
                >
                  <span>{authMode === "password" ? "Sign in" : "Send code"}</span>
                </Button>
              </div>
            </form>
            </div>

            <div className="relative my-5 flex items-center justify-center">
              <div className="flex-1 border-t border-[#e6e6e1]" />
              <span className="px-3 text-[11.5px] font-medium text-[#6b6b6b]">Or sign in with</span>
              <div className="flex-1 border-t border-[#e6e6e1]" />
            </div>

            <GoogleAuthButton
              label="Continue with Google"
              disabled={submitting}
              onSuccessCode={handleGoogleSuccess}
              onError={(message) => setErrorMessage(message)}
            />
          </>
        )}

        <p className="mt-6 text-center text-xs text-[#6b6b6b]">
          Don&apos;t have an account?{" "}
          <Link
            to="/register"
            state={preservedAuthState}
            className="font-semibold text-[#111111] hover:underline underline-offset-2"
          >
            Create account
          </Link>
        </p>
      </div>
    </AuthSplitLayout>
  );
}
