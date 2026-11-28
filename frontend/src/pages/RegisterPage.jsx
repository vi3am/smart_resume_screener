import { useEffect, useRef, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { FiArrowRight, FiEye, FiEyeOff, FiLock, FiMail, FiUser } from "react-icons/fi";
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
  buildPostRegisterNavigationState,
  resolvePostAuthDestination,
  shouldRedirectAuthenticatedAuthRoute,
  validateEmailOnly,
  validateOtpCode,
  validateRegistrationFields,
} from "../context/authValidation.js";
import { readSavedOrganizationId } from "../context/organizationUtils.js";
import { useAuth } from "../hooks/useAuth.js";
import { handleHorizontalTabKeyDown } from "../utils/tabKeyboard.js";

export default function RegisterPage() {
  const {
    user,
    isAuthenticated,
    isBootstrapping,
    verifyLoginOtp,
    resendLoginOtp,
    startPasswordRegister,
    verifyPasswordRegister,
    resendRegisterOtp,
    requestEmailOtp,
    verifyEmailOtp,
    loginWithGoogle,
  } = useAuth();
  const [authMode, setAuthMode] = useState("password");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [challengeStep, setChallengeStep] = useState(null);
  const [otpCode, setOtpCode] = useState("");
  const [otpError, setOtpError] = useState("");
  const [resendingOtp, setResendingOtp] = useState(false);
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

  function completePostRegisterNavigation(profile) {
    const destination = resolvePostAuthDestination(
      profile,
      fromLocation,
      readSavedOrganizationId(),
    );
    navigate(destination, {
      replace: true,
      state: buildPostRegisterNavigationState({ pendingInvitationToken }),
    });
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
      completePostRegisterNavigation(result.profile);
    } catch (error) {
      const parsed = extractApiError(error, "Unable to sign up with Google.");
      setErrorMessage(parsed.message);
      setSubmitting(false);
    }
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setErrorMessage("");
    setFieldErrors({});

    if (authMode === "password") {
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
        const challenge = await startPasswordRegister({
          email: email.trim(),
          password,
          full_name: fullName.trim() || undefined,
        });
        const cooldown = challenge.cooldownSeconds ?? 60;
        setChallengeStep({
          kind: "register_verify",
          challengeToken: challenge.challengeToken,
          maskedEmail: challenge.maskedEmail,
          cooldownSeconds: cooldown,
          cooldownUntil: Date.now() + cooldown * 1000,
        });
        setOtpCode("");
        setOtpError("");
      } catch (error) {
        const parsed = extractApiError(error, "Unable to create account.");
        setErrorMessage(parsed.message);
        setFieldErrors(parsed.fieldErrors);
        focusFirstInvalid(parsed.fieldErrors);
      } finally {
        setSubmitting(false);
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
      const response = await requestEmailOtp({
        email: trimmedEmail,
        purpose: "register",
      });
      const cooldown = response?.cooldown_seconds ?? 60;
      setChallengeStep({
        kind: "passwordless_register",
        email: trimmedEmail,
        fullName: fullName.trim() || undefined,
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
      let profile;
      if (challengeStep.kind === "login_2fa") {
        profile = await verifyLoginOtp({
          challenge_token: challengeStep.challengeToken,
          code: check.cleanedCode,
        });
      } else if (challengeStep.kind === "register_verify") {
        profile = await verifyPasswordRegister({
          challenge_token: challengeStep.challengeToken,
          code: check.cleanedCode,
        });
      } else {
        profile = await verifyEmailOtp({
          email: challengeStep.email,
          code: check.cleanedCode,
          purpose: "register",
          full_name: challengeStep.fullName,
        });
      }
      completePostRegisterNavigation(profile);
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
      if (challengeStep.kind === "login_2fa" || challengeStep.kind === "register_verify") {
        const refreshed =
          challengeStep.kind === "login_2fa"
            ? await resendLoginOtp(challengeStep.challengeToken)
            : await resendRegisterOtp(challengeStep.challengeToken);
        const cooldown = refreshed.cooldownSeconds ?? 60;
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
          purpose: "register",
        });
        const cooldown = response?.cooldown_seconds ?? 60;
        setChallengeStep((prev) =>
          prev
            ? {
                ...prev,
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

  const passwordDescribedBy = fieldErrors.password ? "register-password-error" : undefined;

  return (
    <AuthSplitLayout
      variant="register"
      topLinkTo="/login"
      topLinkState={preservedAuthState}
      topLinkLabel="Sign in"
      footerText=""
    >
      <div>
        <div className="mb-6 text-center">
          <h1 className="text-[28px] sm:text-[32px] font-semibold text-ink tracking-[-0.035em] leading-[1.12]">
            {challengeStep
              ? challengeStep.kind === "login_2fa"
                ? "Verify sign in"
                : "Verify email"
              : "Create account"}
          </h1>
          {challengeStep && (
            <p className="text-xs sm:text-[13px] text-ink-muted mt-1.5">
              Enter your 6-digit code.
            </p>
          )}
        </div>

        <div className="space-y-3 mb-5 empty:mb-0">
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

        {challengeStep ? (
          <OtpVerificationStep
            key={challengeStep.kind}
            idPrefix="register"
            emailLabel={
              challengeStep.kind === "register_verify" || challengeStep.kind === "login_2fa"
                ? challengeStep.maskedEmail
                : challengeStep.email
            }
            title={
              challengeStep.kind === "login_2fa"
                ? "Two-factor verification required"
                : "Confirm your work email"
            }
            description={
              challengeStep.kind === "login_2fa"
                ? `Enter the 6-digit code sent to ${challengeStep.maskedEmail} to finish signing in.`
                : undefined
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
            submitLabel={
              challengeStep.kind === "login_2fa"
                ? "Verify & sign in"
                : "Verify & create account"
            }
            backLabel={
              challengeStep.kind === "login_2fa"
                ? "Back to sign up"
                : "Edit registration details"
            }
          />
        ) : (
          <>
            <div
              role="tablist"
              aria-label="Registration method"
              className="grid grid-cols-2 gap-1 rounded-full border border-line bg-surface-subtle p-1 mb-5"
            >
              <button
                id="register-auth-tab-password"
                type="button"
                role="tab"
                aria-selected={authMode === "password"}
                aria-controls="register-auth-tabpanel"
                tabIndex={authMode === "password" ? 0 : -1}
                onClick={() => handleModeSwitch("password")}
                onKeyDown={(event) =>
                  handleHorizontalTabKeyDown(
                    event,
                    ["password", "otp"],
                    "password",
                    handleModeSwitch,
                    "register-auth-tab-",
                  )
                }
                className={`rounded-full px-3 py-1.5 text-xs font-semibold transition-colors ${
                  authMode === "password"
                    ? "bg-[#111111] text-white shadow-2xs"
                    : "text-ink-secondary hover:text-ink"
                }`}
              >
                Password
              </button>
              <button
                id="register-auth-tab-otp"
                type="button"
                role="tab"
                aria-selected={authMode === "otp"}
                aria-controls="register-auth-tabpanel"
                tabIndex={authMode === "otp" ? 0 : -1}
                onClick={() => handleModeSwitch("otp")}
                onKeyDown={(event) =>
                  handleHorizontalTabKeyDown(
                    event,
                    ["password", "otp"],
                    "otp",
                    handleModeSwitch,
                    "register-auth-tab-",
                  )
                }
                className={`rounded-full px-3 py-1.5 text-xs font-semibold transition-colors ${
                  authMode === "otp"
                    ? "bg-[#111111] text-white shadow-2xs"
                    : "text-ink-secondary hover:text-ink"
                }`}
              >
                Email OTP
              </button>
            </div>

            <div
              id="register-auth-tabpanel"
              role="tabpanel"
              aria-labelledby={`register-auth-tab-${authMode}`}
            >
              <form onSubmit={handleSubmit} className="space-y-3.5" noValidate>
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
                  rounded="pill"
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
                label="Email"
                required
                error={fieldErrors.email}
              >
                <Input
                  ref={emailRef}
                  id="register-email"
                  name="email"
                  type="email"
                  rounded="pill"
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
                  placeholder="you@company.com"
                />
              </Field>

              {authMode === "password" && (
                <>
                  <Field
                    id="register-password"
                    label="Password"
                    required
                    error={fieldErrors.password}
                  >
                    <Input
                      ref={passwordRef}
                      id="register-password"
                      name="password"
                      type={showPassword ? "text" : "password"}
                      rounded="pill"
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
                      placeholder="8+ characters"
                      trailingAction={
                        <button
                          type="button"
                          onClick={() => setShowPassword((prev) => !prev)}
                          aria-label={showPassword ? "Hide password" : "Show password"}
                          aria-pressed={showPassword}
                          className="min-h-8.5 min-w-8.5 inline-flex items-center justify-center rounded-full text-ink-muted hover:text-ink hover:bg-surface-subtle transition-colors"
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
                      rounded="pill"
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
                      placeholder="Repeat password"
                      trailingAction={
                        <button
                          type="button"
                          onClick={() => setShowConfirmPassword((prev) => !prev)}
                          aria-label={
                            showConfirmPassword ? "Hide confirm password" : "Show confirm password"
                          }
                          aria-pressed={showConfirmPassword}
                          className="min-h-8.5 min-w-8.5 inline-flex items-center justify-center rounded-full text-ink-muted hover:text-ink hover:bg-surface-subtle transition-colors"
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
                </>
              )}

              <Button
                type="submit"
                size="lg"
                loading={submitting}
                loadingLabel="Sending code..."
                className="w-full mt-1"
              >
                <span>Continue</span>
                <FiArrowRight className="h-4 w-4" aria-hidden="true" />
              </Button>
            </form>
            </div>

            <div className="relative my-5 flex items-center">
              <div className="flex-1 border-t border-line" />
              <span className="px-3 text-xs text-ink-muted">or</span>
              <div className="flex-1 border-t border-line" />
            </div>

            <GoogleAuthButton
              label="Continue with Google"
              disabled={submitting}
              onSuccessCode={handleGoogleSuccess}
              onError={(message) => setErrorMessage(message)}
            />
          </>
        )}

        <p className="mt-6 text-center text-xs text-ink-muted">
          Have an account?{" "}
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
