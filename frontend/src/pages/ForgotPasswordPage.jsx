import { useEffect, useRef, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { FiArrowLeft, FiArrowRight, FiCheckCircle, FiLock, FiMail } from "react-icons/fi";
import {
  confirmPasswordReset,
  requestPasswordReset,
  verifyPasswordResetOtp,
} from "../api/authApi.js";
import { extractApiError } from "../api/errorMessage.js";
import OtpVerificationStep from "../components/auth/OtpVerificationStep.jsx";
import FullPageLoader from "../components/feedback/FullPageLoader.jsx";
import GlobalNoticeBanner from "../components/feedback/GlobalNoticeBanner.jsx";
import AuthSplitLayout from "../components/layout/AuthSplitLayout.jsx";
import Button from "../components/ui/Button.jsx";
import Field from "../components/ui/Field.jsx";
import Input from "../components/ui/Input.jsx";
import {
  resolvePostAuthDestination,
  shouldRedirectAuthenticatedAuthRoute,
  validateEmailOnly,
  validateNewPasswordFields,
  validateOtpCode,
} from "../context/authValidation.js";
import { readSavedOrganizationId } from "../context/organizationUtils.js";
import { useAuth } from "../hooks/useAuth.js";

export default function ForgotPasswordPage() {
  const { user, isAuthenticated, isBootstrapping } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();

  const [email, setEmail] = useState(() =>
    typeof location.state?.email === "string" ? location.state.email : "",
  );
  const [step, setStep] = useState(null);
  const [code, setCode] = useState("");
  const [otpError, setOtpError] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showNewPassword, setShowNewPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});
  const [submitting, setSubmitting] = useState(false);
  const [resending, setResending] = useState(false);

  const emailRef = useRef(null);
  const newPasswordRef = useRef(null);

  useEffect(() => {
    document.title = "Reset password — Smart Resume Screener";
  }, []);

  if (isBootstrapping) {
    return <FullPageLoader label="Checking your session..." />;
  }

  if (shouldRedirectAuthenticatedAuthRoute({ isAuthenticated, submitting })) {
    const destination = resolvePostAuthDestination(
      user,
      null,
      readSavedOrganizationId(),
    );
    return <Navigate to={destination} replace />;
  }

  function resetToEmailStep() {
    setStep(null);
    setCode("");
    setOtpError("");
    setNewPassword("");
    setConfirmPassword("");
    setErrorMessage("");
    setFieldErrors({});
  }

  async function handleRequestReset(event) {
    event.preventDefault();
    setErrorMessage("");
    setOtpError("");
    setFieldErrors({});

    const check = validateEmailOnly({ email });
    if (!check.valid) {
      setFieldErrors(check.fieldErrors);
      setErrorMessage(check.summaryMessage);
      emailRef.current?.focus();
      return;
    }

    const trimmedEmail = email.trim();
    setSubmitting(true);
    try {
      const response = await requestPasswordReset({ email: trimmedEmail });
      const cooldown = response?.cooldown_seconds ?? 60;
      setStep({
        stage: "verify",
        email: trimmedEmail,
        notice:
          response?.message ||
          "If an account exists for this email, a password reset code has been sent.",
        cooldownSeconds: cooldown,
        cooldownUntil: Date.now() + cooldown * 1000,
      });
      setCode("");
      setOtpError("");
      setNewPassword("");
      setConfirmPassword("");
    } catch (error) {
      const parsed = extractApiError(error, "Unable to send password reset code.");
      setErrorMessage(parsed.message);
      setFieldErrors(parsed.fieldErrors);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleResendCode() {
    if (!step || step.stage !== "verify" || resending) return;
    setErrorMessage("");
    setOtpError("");
    setResending(true);
    try {
      const response = await requestPasswordReset({ email: step.email });
      const cooldown = response?.cooldown_seconds ?? 60;
      setCode("");
      setStep((prev) =>
        prev && prev.stage === "verify"
          ? {
              ...prev,
              notice: response?.message || prev.notice,
              cooldownSeconds: cooldown,
              cooldownUntil: Date.now() + cooldown * 1000,
            }
          : prev,
      );
    } catch (error) {
      const parsed = extractApiError(error, "Unable to resend verification code.");
      setOtpError(parsed.message);
    } finally {
      setResending(false);
    }
  }

  async function handleVerifyOtp(event) {
    event.preventDefault();
    if (!step || step.stage !== "verify") return;

    setErrorMessage("");
    setOtpError("");
    const check = validateOtpCode(code);
    if (!check.valid) {
      setOtpError(check.errorMessage);
      return;
    }

    setSubmitting(true);
    try {
      const response = await verifyPasswordResetOtp({
        email: step.email,
        code: check.cleanedCode,
      });
      setStep({
        stage: "reset",
        email: step.email,
        resetToken: response.reset_token,
      });
      setCode("");
      setOtpError("");
      setNewPassword("");
      setConfirmPassword("");
      setFieldErrors({});
      window.requestAnimationFrame(() => newPasswordRef.current?.focus());
    } catch (error) {
      const parsed = extractApiError(error, "Invalid or expired verification code.");
      setOtpError(parsed.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleConfirmReset(event) {
    event.preventDefault();
    if (!step || step.stage !== "reset") return;

    setErrorMessage("");
    setFieldErrors({});
    const check = validateNewPasswordFields({
      newPassword,
      confirmPassword,
    });
    if (!check.valid) {
      setFieldErrors(check.fieldErrors);
      setErrorMessage(check.summaryMessage);
      return;
    }

    setSubmitting(true);
    try {
      await confirmPasswordReset({
        reset_token: step.resetToken,
        new_password: newPassword,
      });
      navigate("/login", {
        replace: true,
        state: {
          passwordResetSuccess: true,
          email: step.email,
        },
      });
    } catch (error) {
      const parsed = extractApiError(error, "Unable to reset password.");
      setErrorMessage(parsed.message);
      setFieldErrors(parsed.fieldErrors);
      setSubmitting(false);
    }
  }

  const heading =
    step?.stage === "verify" ? (
      <>
        <span className="text-[#6b6b6b]">Verify</span> reset code
      </>
    ) : step?.stage === "reset" ? (
      <>
        <span className="text-[#6b6b6b]">Set</span> new password
      </>
    ) : (
      <>
        <span className="text-[#6b6b6b]">Forgot</span> password
      </>
    );

  const subtitle =
    step?.stage === "verify"
      ? "Enter the 6-digit code sent to your email."
      : step?.stage === "reset"
        ? "Code verified. Choose a new password for your account."
        : "Enter your account email and we will send you a 6-digit reset code.";

  return (
    <AuthSplitLayout
      variant="login"
      topLinkTo="/login"
      topLinkLabel="Sign in"
      footerText=""
    >
      <div>
        <div className="mb-6 text-center">
          <h1 className="text-[26px] sm:text-[28px] font-medium text-[#111111] tracking-[-0.035em] leading-[1.12]">
            {heading}
          </h1>
          <p className="text-[13.5px] text-[#595959] mt-1.5 max-w-[300px] mx-auto leading-relaxed">
            {subtitle}
          </p>
        </div>

        <div className="space-y-3 mb-5 empty:mb-0">
          {errorMessage && (
            <GlobalNoticeBanner
              variant="error"
              message={errorMessage}
            />
          )}
        </div>

        {step?.stage === "verify" ? (
          <OtpVerificationStep
            key={`forgot-${step.email}`}
            idPrefix="forgot"
            emailLabel={step.email}
            title="Reset code sent"
            description={step.notice}
            code={code}
            onCodeChange={(digits) => {
              setCode(digits);
              if (otpError) setOtpError("");
            }}
            error={otpError}
            submitting={submitting}
            resending={resending}
            cooldownSeconds={step.cooldownSeconds}
            cooldownUntil={step.cooldownUntil}
            onSubmit={handleVerifyOtp}
            onResend={handleResendCode}
            onBack={resetToEmailStep}
            submitLabel="Verify code"
            backLabel="Use a different email"
          />
        ) : step?.stage === "reset" ? (
          <form onSubmit={handleConfirmReset} className="space-y-3.5" noValidate>
            <div className="rounded-[12px] border border-[#e6e6e1] bg-[#f7f7f5] px-4 py-3 text-xs text-[#595959] flex items-start gap-2.5">
              <FiCheckCircle className="h-4 w-4 text-emerald-600 shrink-0 mt-0.5" aria-hidden="true" />
              <div>
                <p className="font-semibold text-[#111111] wrap-anywhere">{step.email}</p>
                <p className="mt-0.5 leading-relaxed">
                  Verification code confirmed. Enter your new password below.
                </p>
              </div>
            </div>

            <Field
              id="reset-new-password"
              label="New password"
              required
              error={fieldErrors.newPassword || fieldErrors.new_password}
              helpText="8 to 72 characters."
            >
              <Input
                ref={newPasswordRef}
                id="reset-new-password"
                name="new_password"
                type={showNewPassword ? "text" : "password"}
                autoComplete="new-password"
                required
                leadingIcon={FiLock}
                invalid={Boolean(fieldErrors.newPassword || fieldErrors.new_password)}
                value={newPassword}
                onChange={(event) => {
                  setNewPassword(event.target.value);
                  if (fieldErrors.newPassword || fieldErrors.new_password) {
                    setFieldErrors((prev) => ({
                      ...prev,
                      newPassword: undefined,
                      new_password: undefined,
                    }));
                  }
                }}
                placeholder="New password"
                className="min-h-11 rounded-[12px]! border-[#e2e2dc] bg-white hover:border-[#b5b5ae] shadow-none! pr-16!"
                trailingAction={
                  <button
                    type="button"
                    onClick={() => setShowNewPassword((prev) => !prev)}
                    aria-label={showNewPassword ? "Hide password" : "Show password"}
                    aria-pressed={showNewPassword}
                    className="px-2.5 py-1 rounded-md text-xs font-medium text-[#595959] hover:text-[#111111] transition-colors"
                  >
                    {showNewPassword ? "Hide" : "Show"}
                  </button>
                }
              />
            </Field>

            <Field
              id="reset-confirm-password"
              label="Confirm new password"
              required
              error={fieldErrors.confirmPassword}
            >
              <Input
                id="reset-confirm-password"
                name="confirm_password"
                type={showConfirmPassword ? "text" : "password"}
                autoComplete="new-password"
                required
                leadingIcon={FiLock}
                invalid={Boolean(fieldErrors.confirmPassword)}
                value={confirmPassword}
                onChange={(event) => {
                  setConfirmPassword(event.target.value);
                  if (fieldErrors.confirmPassword) {
                    setFieldErrors((prev) => ({ ...prev, confirmPassword: undefined }));
                  }
                }}
                placeholder="Confirm new password"
                className="min-h-11 rounded-[12px]! border-[#e2e2dc] bg-white hover:border-[#b5b5ae] shadow-none! pr-16!"
                trailingAction={
                  <button
                    type="button"
                    onClick={() => setShowConfirmPassword((prev) => !prev)}
                    aria-label={showConfirmPassword ? "Hide password" : "Show password"}
                    aria-pressed={showConfirmPassword}
                    className="px-2.5 py-1 rounded-md text-xs font-medium text-[#595959] hover:text-[#111111] transition-colors"
                  >
                    {showConfirmPassword ? "Hide" : "Show"}
                  </button>
                }
              />
            </Field>

            <div className="kd-glow-wrap flex! w-full pt-1">
              <Button
                type="submit"
                size="lg"
                loading={submitting}
                loadingLabel="Resetting password..."
                className="min-h-11 w-full rounded-full! bg-[#111111]! hover:bg-black! active:bg-black! hover:-translate-y-px border-transparent! text-white! font-medium text-[13.5px] shadow-none!"
              >
                <span>Reset password</span>
                <FiArrowRight className="h-4 w-4" aria-hidden="true" />
              </Button>
            </div>

            <div className="flex items-center justify-start pt-1 text-xs">
              <button
                type="button"
                onClick={resetToEmailStep}
                disabled={submitting}
                className="inline-flex items-center gap-1.5 font-medium text-[#595959] hover:text-[#111111] transition-colors disabled:opacity-50"
              >
                <FiArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Start over with a different email</span>
              </button>
            </div>
          </form>
        ) : (
          <form onSubmit={handleRequestReset} className="space-y-3.5" noValidate>
            <Field
              id="forgot-email"
              label="Email"
              required
              error={fieldErrors.email}
            >
              <Input
                ref={emailRef}
                id="forgot-email"
                name="email"
                type="email"
                autoComplete="email"
                autoCapitalize="none"
                spellCheck={false}
                required
                leadingIcon={FiMail}
                invalid={Boolean(fieldErrors.email)}
                value={email}
                onChange={(event) => {
                  setEmail(event.target.value);
                  if (fieldErrors.email) {
                    setFieldErrors((prev) => ({ ...prev, email: undefined }));
                  }
                }}
                placeholder="Enter your account email"
                className="min-h-11 rounded-[12px]! border-[#e2e2dc] bg-white hover:border-[#b5b5ae] shadow-none!"
              />
            </Field>

            <div className="kd-glow-wrap flex! w-full pt-1">
              <Button
                type="submit"
                size="lg"
                loading={submitting}
                loadingLabel="Sending code..."
                className="min-h-11 w-full rounded-full! bg-[#111111]! hover:bg-black! active:bg-black! hover:-translate-y-px border-transparent! text-white! font-medium text-[13.5px] shadow-none!"
              >
                <span>Send reset code</span>
                <FiArrowRight className="h-4 w-4" aria-hidden="true" />
              </Button>
            </div>
          </form>
        )}

        <p className="mt-6 text-center text-xs text-[#6b6b6b]">
          Remembered your password?{" "}
          <Link
            to="/login"
            className="font-semibold text-[#111111] hover:underline underline-offset-2"
          >
            Back to sign in
          </Link>
        </p>
      </div>
    </AuthSplitLayout>
  );
}
