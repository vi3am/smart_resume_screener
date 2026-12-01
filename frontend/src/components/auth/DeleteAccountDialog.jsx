import { useRef, useState } from "react";
import { FiAlertTriangle, FiEye, FiEyeOff, FiKey, FiLock } from "react-icons/fi";
import { validateOtpCode } from "../../context/authValidation.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import OrganizationDialogFrame from "../organization/OrganizationDialogFrame.jsx";
import Button from "../ui/Button.jsx";
import Field from "../ui/Field.jsx";
import Input from "../ui/Input.jsx";
import OtpVerificationStep from "./OtpVerificationStep.jsx";

export default function DeleteAccountDialog({
  open,
  email = "",
  hasPassword = true,
  submitting = false,
  requestingOtp = false,
  challenge = null,
  serverError = "",
  onRequestOtp,
  onConfirm,
  onClose,
}) {
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [otpCode, setOtpCode] = useState("");
  const [localError, setLocalError] = useState("");
  const passwordInputRef = useRef(null);

  const activeError = localError || serverError;

  async function handlePasswordSubmit(event) {
    event.preventDefault();
    if (submitting) return;
    if (!password) {
      setLocalError("Enter your password to confirm account deletion.");
      return;
    }
    setLocalError("");
    await onConfirm?.({ password });
  }

  async function handleOtpSubmit(event) {
    event.preventDefault();
    if (submitting || !challenge) return;
    const check = validateOtpCode(otpCode);
    if (!check.valid) {
      setLocalError(check.errorMessage);
      return;
    }
    setLocalError("");
    await onConfirm?.({
      challenge_token: challenge.challengeToken,
      code: check.cleanedCode,
    });
  }

  return (
    <OrganizationDialogFrame
      open={open}
      title="Delete your account?"
      description={`You are about to permanently delete ${email || "your account"}.`}
      icon={FiAlertTriangle}
      tone="danger"
      busy={submitting || requestingOtp}
      initialFocusRef={hasPassword ? passwordInputRef : undefined}
      onClose={onClose}
    >
      <GlobalNoticeBanner
        variant="warning"
        title="Warning: This action cannot be undone"
        message="Deleting your account will immediately sign you out everywhere, revoke all sessions, remove your organization memberships, unlink connected sign-in providers, and erase your personal account details."
      />

      {activeError && (
        <GlobalNoticeBanner
          variant="error"
          title="Unable to delete account"
          message={activeError}
        />
      )}

      {hasPassword ? (
        <form onSubmit={handlePasswordSubmit} className="space-y-4" noValidate>
          <Field
            id="delete-account-password"
            label="Confirm your password"
            required
            helpText="Enter your current account password to permanently delete your account."
          >
            <Input
              ref={passwordInputRef}
              id="delete-account-password"
              name="password"
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
              required
              leadingIcon={FiLock}
              invalid={Boolean(activeError)}
              value={password}
              disabled={submitting}
              onChange={(event) => {
                setPassword(event.target.value);
                if (localError) setLocalError("");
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

          <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2.5 pt-2">
            <Button
              type="button"
              variant="secondary"
              disabled={submitting}
              onClick={() => onClose?.()}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              variant="danger"
              disabled={!password}
              loading={submitting}
              loadingLabel="Deleting account..."
            >
              Delete account
            </Button>
          </div>
        </form>
      ) : challenge ? (
        <OtpVerificationStep
          idPrefix="delete-account"
          emailLabel={challenge.maskedEmail}
          title="Verify email code to delete account"
          description={`Enter the 6-digit code sent to ${challenge.maskedEmail} to permanently delete your account.`}
          code={otpCode}
          onCodeChange={(digits) => {
            setOtpCode(digits);
            if (localError) setLocalError("");
          }}
          error={localError}
          submitting={submitting}
          resending={requestingOtp}
          cooldownSeconds={challenge.cooldownSeconds}
          cooldownUntil={challenge.cooldownUntil}
          onSubmit={handleOtpSubmit}
          onResend={onRequestOtp}
          onBack={() => onClose?.()}
          submitLabel="Delete account"
          backLabel="Cancel"
        />
      ) : (
        <div className="space-y-4">
          <p className="text-xs text-ink-secondary leading-relaxed">
            Your account uses passwordless sign-in. Send a 6-digit verification code to{" "}
            <span className="font-semibold text-ink">{email}</span> to confirm permanent account deletion.
          </p>
          <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2.5 pt-1">
            <Button
              type="button"
              variant="secondary"
              disabled={requestingOtp}
              onClick={() => onClose?.()}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant="danger"
              loading={requestingOtp}
              loadingLabel="Sending code..."
              onClick={() => onRequestOtp?.()}
            >
              <FiKey className="h-4 w-4" aria-hidden="true" />
              <span>Send verification code</span>
            </Button>
          </div>
        </div>
      )}
    </OrganizationDialogFrame>
  );
}
