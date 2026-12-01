import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  FiCheckCircle,
  FiEye,
  FiEyeOff,
  FiKey,
  FiLock,
  FiMail,
  FiShield,
  FiTrash2,
  FiUser,
} from "react-icons/fi";
import { toast } from "sonner";
import {
  changePassword,
  deleteAccount,
  disableTwoFactor,
  fetchAuthSecurity,
  requestDeleteAccountOtp,
  requestDisableTwoFactor,
  requestEnableTwoFactor,
  updateUserProfile,
  verifyEnableTwoFactor,
} from "../api/authApi.js";
import { extractApiError } from "../api/errorMessage.js";
import DeleteAccountDialog from "../components/auth/DeleteAccountDialog.jsx";
import OtpVerificationStep from "../components/auth/OtpVerificationStep.jsx";
import GlobalNoticeBanner from "../components/feedback/GlobalNoticeBanner.jsx";
import Badge from "../components/ui/Badge.jsx";
import Button from "../components/ui/Button.jsx";
import Field from "../components/ui/Field.jsx";
import Input from "../components/ui/Input.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import {
  validateOtpCode,
  validatePasswordChangeFields,
} from "../context/authValidation.js";
import { useAuth } from "../hooks/useAuth.js";

function formatVerifiedDate(isoString) {
  if (!isoString) return "";
  try {
    return new Date(isoString).toLocaleDateString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
    });
  } catch {
    return "";
  }
}

function ProfileDetailsCard({
  initialFullName = "",
  email = "",
  submitting = false,
  serverError = "",
  onSubmit,
}) {
  const [fullName, setFullName] = useState(initialFullName);
  const [localError, setLocalError] = useState("");

  const trimmedInitial = initialFullName.trim();
  const trimmedDraft = fullName.trim();
  const unchanged = trimmedDraft === trimmedInitial;
  const activeError = localError || serverError;

  async function handleSubmit(event) {
    event.preventDefault();
    if (submitting) return;
    if (trimmedDraft.length > 160) {
      setLocalError("Full name must be 160 characters or fewer.");
      return;
    }
    setLocalError("");
    await onSubmit?.(trimmedDraft || null);
  }

  return (
    <section className="surface-card p-6 space-y-5" aria-labelledby="profile-details-heading">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 id="profile-details-heading" className="text-base font-semibold text-ink">
            Profile details
          </h2>
          <p className="text-xs text-ink-muted mt-1">
            Update the display name shown across your workspaces.
          </p>
        </div>
        <FiUser className="h-5 w-5 text-ink-muted shrink-0" aria-hidden="true" />
      </div>

      {activeError && (
        <GlobalNoticeBanner variant="error" message={activeError} />
      )}

      <form onSubmit={handleSubmit} className="space-y-4" noValidate>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <Field
            id="account-full-name"
            label="Full name"
            helpText="Up to 160 characters. Leave blank to clear."
          >
            <Input
              id="account-full-name"
              name="full_name"
              type="text"
              maxLength={160}
              leadingIcon={FiUser}
              invalid={Boolean(activeError)}
              disabled={submitting}
              value={fullName}
              onChange={(event) => {
                setFullName(event.target.value);
                if (localError) setLocalError("");
              }}
              placeholder="Your name"
            />
          </Field>

          <Field
            id="account-email-readonly"
            label="Email address"
            helpText="Your primary sign-in email."
          >
            <Input
              id="account-email-readonly"
              type="email"
              leadingIcon={FiMail}
              value={email}
              disabled
              readOnly
            />
          </Field>
        </div>

        <div className="flex justify-end">
          <Button
            type="submit"
            variant="secondary"
            disabled={unchanged}
            loading={submitting}
            loadingLabel="Saving..."
          >
            Save changes
          </Button>
        </div>
      </form>
    </section>
  );
}

export default function AccountSecurityPage() {
  const { user, refreshUser, clearLocalSession } = useAuth();
  const navigate = useNavigate();
  const [security, setSecurity] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [actionError, setActionError] = useState("");

  const [savingProfile, setSavingProfile] = useState(false);
  const [profileError, setProfileError] = useState("");

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmNewPassword, setConfirmNewPassword] = useState("");
  const [showCurrentPassword, setShowCurrentPassword] = useState(false);
  const [showNewPassword, setShowNewPassword] = useState(false);
  const [showConfirmNewPassword, setShowConfirmNewPassword] = useState(false);
  const [passwordFieldErrors, setPasswordFieldErrors] = useState({});
  const [passwordFormError, setPasswordFormError] = useState("");
  const [changingPassword, setChangingPassword] = useState(false);

  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);
  const [deleteChallenge, setDeleteChallenge] = useState(null);
  const [requestingDeleteOtp, setRequestingDeleteOtp] = useState(false);
  const [deletingAccount, setDeletingAccount] = useState(false);
  const [deleteError, setDeleteError] = useState("");

  const [enableChallenge, setEnableChallenge] = useState(null);
  const [otpCode, setOtpCode] = useState("");
  const [otpError, setOtpError] = useState("");
  const [requestingEnable, setRequestingEnable] = useState(false);
  const [verifyingEnable, setVerifyingEnable] = useState(false);

  const [disablePassword, setDisablePassword] = useState("");
  const [disablePasswordError, setDisablePasswordError] = useState("");
  const [showDisablePassword, setShowDisablePassword] = useState(false);
  const [disableChallenge, setDisableChallenge] = useState(null);
  const [disableOtpCode, setDisableOtpCode] = useState("");
  const [disableOtpError, setDisableOtpError] = useState("");
  const [requestingDisableOtp, setRequestingDisableOtp] = useState(false);
  const [disabling, setDisabling] = useState(false);

  const loadSecurity = useCallback(async () => {
    setLoading(true);
    setLoadError("");
    try {
      const data = await fetchAuthSecurity();
      setSecurity(data);
    } catch (error) {
      const parsed = extractApiError(error, "Unable to load your security settings.");
      setLoadError(parsed.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;

    fetchAuthSecurity()
      .then((data) => {
        if (cancelled) return;
        setSecurity(data);
        setLoadError("");
        setLoading(false);
      })
      .catch((error) => {
        if (cancelled) return;
        const parsed = extractApiError(error, "Unable to load your security settings.");
        setLoadError(parsed.message);
        setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  async function handleStartEnable2FA() {
    setActionError("");
    setOtpError("");
    setRequestingEnable(true);
    try {
      const challenge = await requestEnableTwoFactor();
      const cooldown = challenge.cooldown_seconds ?? 60;
      setEnableChallenge({
        challengeToken: challenge.challenge_token,
        maskedEmail: challenge.masked_email,
        cooldownSeconds: cooldown,
        cooldownUntil: Date.now() + cooldown * 1000,
      });
      setOtpCode("");
    } catch (error) {
      const parsed = extractApiError(error, "Unable to send 2FA verification code.");
      if (enableChallenge) {
        setOtpError(parsed.message);
      } else {
        setActionError(parsed.message);
      }
    } finally {
      setRequestingEnable(false);
    }
  }

  async function handleVerifyEnable2FA(event) {
    event.preventDefault();
    if (!enableChallenge) return;

    setOtpError("");
    setActionError("");
    const check = validateOtpCode(otpCode);
    if (!check.valid) {
      setOtpError(check.errorMessage);
      return;
    }

    setVerifyingEnable(true);
    try {
      const updated = await verifyEnableTwoFactor({
        challenge_token: enableChallenge.challengeToken,
        code: check.cleanedCode,
      });
      setSecurity(updated);
      setEnableChallenge(null);
      setOtpCode("");
      toast.success("Email two-factor authentication enabled.");
    } catch (error) {
      const parsed = extractApiError(error, "Invalid or expired verification code.");
      setOtpError(parsed.message);
    } finally {
      setVerifyingEnable(false);
    }
  }

  async function handleDisable2FA(event) {
    event.preventDefault();
    if (!security || !security.has_password) return;

    setActionError("");
    setDisablePasswordError("");
    if (!disablePassword) {
      setDisablePasswordError("Enter your current password to disable two-factor authentication.");
      return;
    }

    setDisabling(true);
    try {
      const updated = await disableTwoFactor({
        password: disablePassword,
      });
      setSecurity(updated);
      setDisablePassword("");
      setDisablePasswordError("");
      setDisableChallenge(null);
      setDisableOtpCode("");
      setDisableOtpError("");
      toast.success("Email two-factor authentication disabled.");
    } catch (error) {
      const parsed = extractApiError(error, "Unable to disable two-factor authentication.");
      setDisablePasswordError(parsed.message);
    } finally {
      setDisabling(false);
    }
  }

  async function handleStartDisable2FA() {
    setActionError("");
    setDisableOtpError("");
    setRequestingDisableOtp(true);
    try {
      const challenge = await requestDisableTwoFactor();
      const cooldown = challenge.cooldown_seconds ?? 60;
      setDisableChallenge({
        challengeToken: challenge.challenge_token,
        maskedEmail: challenge.masked_email,
        cooldownSeconds: cooldown,
        cooldownUntil: Date.now() + cooldown * 1000,
      });
      setDisableOtpCode("");
    } catch (error) {
      const parsed = extractApiError(error, "Unable to send verification code.");
      if (disableChallenge) {
        setDisableOtpError(parsed.message);
      } else {
        setActionError(parsed.message);
      }
    } finally {
      setRequestingDisableOtp(false);
    }
  }

  async function handleVerifyDisable2FA(event) {
    event.preventDefault();
    if (!disableChallenge) return;

    setActionError("");
    setDisableOtpError("");
    const check = validateOtpCode(disableOtpCode);
    if (!check.valid) {
      setDisableOtpError(check.errorMessage);
      return;
    }

    setDisabling(true);
    try {
      const updated = await disableTwoFactor({
        challenge_token: disableChallenge.challengeToken,
        code: check.cleanedCode,
      });
      setSecurity(updated);
      setDisableChallenge(null);
      setDisableOtpCode("");
      setDisableOtpError("");
      toast.success("Email two-factor authentication disabled.");
    } catch (error) {
      const parsed = extractApiError(error, "Invalid or expired verification code.");
      setDisableOtpError(parsed.message);
    } finally {
      setDisabling(false);
    }
  }

  const googleConnected = Boolean(security?.oauth_providers?.includes("google"));
  const ownedOrganizations = (user?.organizations ?? []).filter((org) => org.role === "owner");

  async function handleSaveProfile(nextFullName) {
    setProfileError("");
    setSavingProfile(true);
    try {
      await updateUserProfile({ full_name: nextFullName });
      await refreshUser();
      toast.success("Profile details updated.");
    } catch (error) {
      const parsed = extractApiError(error, "Unable to update your profile.");
      setProfileError(parsed.message);
    } finally {
      setSavingProfile(false);
    }
  }

  async function handleChangePassword(event) {
    event.preventDefault();
    setPasswordFormError("");
    setPasswordFieldErrors({});

    const check = validatePasswordChangeFields({
      currentPassword,
      newPassword,
      confirmPassword: confirmNewPassword,
    });
    if (!check.valid) {
      setPasswordFieldErrors(check.fieldErrors);
      setPasswordFormError(check.summaryMessage);
      return;
    }

    setChangingPassword(true);
    try {
      const updated = await changePassword({
        current_password: currentPassword,
        new_password: newPassword,
      });
      setSecurity(updated);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmNewPassword("");
      toast.success("Password updated. Other sessions have been signed out.");
    } catch (error) {
      const parsed = extractApiError(error, "Unable to update your password.");
      setPasswordFormError(parsed.message);
      setPasswordFieldErrors(parsed.fieldErrors);
    } finally {
      setChangingPassword(false);
    }
  }

  async function handleRequestDeleteOtp() {
    setDeleteError("");
    setRequestingDeleteOtp(true);
    try {
      const challenge = await requestDeleteAccountOtp();
      const cooldown = challenge.cooldown_seconds ?? 60;
      setDeleteChallenge({
        challengeToken: challenge.challenge_token,
        maskedEmail: challenge.masked_email,
        cooldownSeconds: cooldown,
        cooldownUntil: Date.now() + cooldown * 1000,
      });
    } catch (error) {
      const parsed = extractApiError(error, "Unable to send verification code.");
      setDeleteError(parsed.message);
    } finally {
      setRequestingDeleteOtp(false);
    }
  }

  async function handleConfirmDeleteAccount(payload) {
    setDeleteError("");
    setDeletingAccount(true);
    try {
      await deleteAccount(payload);
      setDeleteDialogOpen(false);
      setDeleteChallenge(null);
      clearLocalSession("Your account has been permanently deleted.");
      toast.success("Your account has been deleted.");
      navigate("/login", { replace: true });
    } catch (error) {
      const parsed = extractApiError(error, "Unable to delete your account.");
      setDeleteError(parsed.message);
    } finally {
      setDeletingAccount(false);
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Account & security"
        description="Manage your profile details, password, two-factor authentication, and account deletion."
      />

      {loadError && (
        <GlobalNoticeBanner
          variant="error"
          message={loadError}
          action={
            <Button variant="secondary" size="sm" onClick={() => void loadSecurity()}>
              Retry
            </Button>
          }
        />
      )}

      {actionError && (
        <GlobalNoticeBanner
          variant="error"
          message={actionError}
          onDismiss={() => setActionError("")}
        />
      )}

      {loading ? (
        <div className="surface-card p-6 text-sm text-ink-muted">
          Loading account security settings...
        </div>
      ) : security ? (
        <div className="space-y-5">
          <ProfileDetailsCard
            key={`profile-${user?.id ?? "self"}-${user?.full_name ?? ""}`}
            initialFullName={user?.full_name ?? ""}
            email={security.email}
            submitting={savingProfile}
            serverError={profileError}
            onSubmit={handleSaveProfile}
          />

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 items-start">
          <section className="surface-card p-6 space-y-5" aria-labelledby="identity-methods-heading">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 id="identity-methods-heading" className="text-base font-semibold text-ink">
                  Identity & sign-in methods
                </h2>
                <p className="text-xs text-ink-muted mt-1">
                  Overview of how you can sign in to Smart Resume Screener.
                </p>
              </div>
              <FiMail className="h-5 w-5 text-ink-muted shrink-0" aria-hidden="true" />
            </div>

            <dl className="divide-y divide-line text-sm">
              <div className="py-3 flex flex-wrap items-center justify-between gap-2">
                <dt className="text-ink-secondary font-medium">Primary email</dt>
                <dd className="flex items-center gap-2 font-medium text-ink">
                  <span className="wrap-anywhere">{security.email}</span>
                  {security.email_verified ? (
                    <Badge variant="success" icon={FiCheckCircle}>
                      Verified
                    </Badge>
                  ) : (
                    <Badge variant="warning">Unverified</Badge>
                  )}
                </dd>
              </div>

              {security.email_verified && security.email_verified_at && (
                <div className="py-3 flex flex-wrap items-center justify-between gap-2">
                  <dt className="text-ink-secondary font-medium">Verified on</dt>
                  <dd className="text-ink-muted text-xs">
                    {formatVerifiedDate(security.email_verified_at)}
                  </dd>
                </div>
              )}

              <div className="py-3 flex flex-wrap items-center justify-between gap-2">
                <dt className="text-ink-secondary font-medium">Password sign-in</dt>
                <dd>
                  {security.has_password ? (
                    <Badge variant="neutral" icon={FiLock}>
                      Configured
                    </Badge>
                  ) : (
                    <Badge variant="info">Passwordless only</Badge>
                  )}
                </dd>
              </div>

              <div className="py-3 flex flex-wrap items-center justify-between gap-2">
                <dt className="text-ink-secondary font-medium">Google OAuth</dt>
                <dd>
                  {googleConnected ? (
                    <Badge variant="success" icon={FiCheckCircle}>
                      Connected
                    </Badge>
                  ) : (
                    <Badge variant="neutral">Not linked</Badge>
                  )}
                </dd>
              </div>
            </dl>
          </section>

          <section className="surface-card p-6 space-y-5" aria-labelledby="two-factor-heading">
            <div className="flex items-start justify-between gap-3">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h2 id="two-factor-heading" className="text-base font-semibold text-ink">
                    Email two-factor authentication
                  </h2>
                  {security.two_factor_enabled ? (
                    <Badge variant="success" dot>
                      Enabled
                    </Badge>
                  ) : (
                    <Badge variant="neutral" dot>
                      Disabled
                    </Badge>
                  )}
                </div>
                <p className="text-xs text-ink-muted mt-1 leading-relaxed">
                  When enabled, signing in with your password or Google account requires a 6-digit one-time code sent
                  to your verified email address.
                </p>
              </div>
              <FiShield className="h-5 w-5 text-ink-muted shrink-0" aria-hidden="true" />
            </div>

            {security.two_factor_enabled ? (
              security.has_password ? (
                <form onSubmit={handleDisable2FA} className="space-y-4 pt-1" noValidate>
                  <Field
                    id="disable-2fa-password"
                    label="Confirm current password"
                    required
                    error={disablePasswordError}
                    helpText="Enter your account password to turn off email 2FA."
                  >
                    <Input
                      id="disable-2fa-password"
                      name="password"
                      type={showDisablePassword ? "text" : "password"}
                      autoComplete="current-password"
                      required
                      leadingIcon={FiLock}
                      invalid={Boolean(disablePasswordError)}
                      aria-describedby={
                        disablePasswordError ? "disable-2fa-password-error" : "disable-2fa-password-help"
                      }
                      value={disablePassword}
                      onChange={(e) => {
                        setDisablePassword(e.target.value);
                        if (disablePasswordError) setDisablePasswordError("");
                      }}
                      placeholder="Current password"
                      trailingAction={
                        <button
                          type="button"
                          onClick={() => setShowDisablePassword((prev) => !prev)}
                          aria-label={showDisablePassword ? "Hide password" : "Show password"}
                          aria-pressed={showDisablePassword}
                          className="min-h-8.5 min-w-8.5 inline-flex items-center justify-center rounded-md text-ink-muted hover:text-ink hover:bg-surface-subtle transition-colors"
                        >
                          {showDisablePassword ? (
                            <FiEyeOff className="h-4 w-4" aria-hidden="true" />
                          ) : (
                            <FiEye className="h-4 w-4" aria-hidden="true" />
                          )}
                        </button>
                      }
                    />
                  </Field>

                  <Button
                    type="submit"
                    variant="secondary"
                    loading={disabling}
                    loadingLabel="Disabling..."
                  >
                    Disable Email 2FA
                  </Button>
                </form>
              ) : disableChallenge ? (
                <OtpVerificationStep
                  idPrefix="disable-2fa"
                  emailLabel={disableChallenge.maskedEmail}
                  title="Confirm disabling Email 2FA"
                  description={`Enter the 6-digit code sent to ${disableChallenge.maskedEmail} to turn off email 2FA.`}
                  code={disableOtpCode}
                  onCodeChange={(digits) => {
                    setDisableOtpCode(digits);
                    if (disableOtpError) setDisableOtpError("");
                  }}
                  error={disableOtpError}
                  submitting={disabling}
                  resending={requestingDisableOtp}
                  cooldownSeconds={disableChallenge.cooldownSeconds}
                  cooldownUntil={disableChallenge.cooldownUntil}
                  onSubmit={handleVerifyDisable2FA}
                  onResend={handleStartDisable2FA}
                  onBack={() => {
                    setDisableChallenge(null);
                    setDisableOtpCode("");
                    setDisableOtpError("");
                  }}
                  submitLabel="Disable Email 2FA"
                  backLabel="Cancel"
                />
              ) : (
                <div className="space-y-3 pt-1">
                  <p className="text-xs text-ink-secondary">
                    Your account uses passwordless sign-in. Verify a one-time email code to turn off
                    email 2FA.
                  </p>
                  <Button
                    type="button"
                    variant="secondary"
                    loading={requestingDisableOtp}
                    loadingLabel="Sending code..."
                    onClick={handleStartDisable2FA}
                  >
                    <FiKey className="h-4 w-4" aria-hidden="true" />
                    <span>Send code to disable Email 2FA</span>
                  </Button>
                </div>
              )
            ) : enableChallenge ? (
              <OtpVerificationStep
                idPrefix="enable-2fa"
                emailLabel={enableChallenge.maskedEmail}
                title="Confirm enabling Email 2FA"
                code={otpCode}
                onCodeChange={(digits) => {
                  setOtpCode(digits);
                  if (otpError) setOtpError("");
                }}
                error={otpError}
                submitting={verifyingEnable}
                resending={requestingEnable}
                cooldownSeconds={enableChallenge.cooldownSeconds}
                cooldownUntil={enableChallenge.cooldownUntil}
                onSubmit={handleVerifyEnable2FA}
                onResend={handleStartEnable2FA}
                onBack={() => {
                  setEnableChallenge(null);
                  setOtpCode("");
                  setOtpError("");
                }}
                submitLabel="Enable Email 2FA"
                backLabel="Cancel"
              />
            ) : (
              <div className="pt-1">
                <Button
                  type="button"
                  loading={requestingEnable}
                  loadingLabel="Sending code..."
                  onClick={handleStartEnable2FA}
                >
                  <FiKey className="h-4 w-4" aria-hidden="true" />
                  <span>Enable Email 2FA</span>
                </Button>
              </div>
            )}
          </section>
        </div>

          <section className="surface-card p-6 space-y-5" aria-labelledby="password-settings-heading">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 id="password-settings-heading" className="text-base font-semibold text-ink">
                  Password
                </h2>
                <p className="text-xs text-ink-muted mt-1">
                  {security.has_password
                    ? "Change your account password. Other active sessions will be signed out."
                    : "Your account currently signs in without a password (Google or Email OTP)."}
                </p>
              </div>
              <FiLock className="h-5 w-5 text-ink-muted shrink-0" aria-hidden="true" />
            </div>

            {security.has_password ? (
              <form onSubmit={handleChangePassword} className="space-y-4" noValidate>
                {passwordFormError && (
                  <GlobalNoticeBanner variant="error" message={passwordFormError} />
                )}

                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  <Field
                    id="change-current-password"
                    label="Current password"
                    required
                    error={passwordFieldErrors.currentPassword}
                  >
                    <Input
                      id="change-current-password"
                      name="current_password"
                      type={showCurrentPassword ? "text" : "password"}
                      autoComplete="current-password"
                      required
                      leadingIcon={FiLock}
                      invalid={Boolean(passwordFieldErrors.currentPassword)}
                      value={currentPassword}
                      disabled={changingPassword}
                      onChange={(e) => {
                        setCurrentPassword(e.target.value);
                        if (passwordFieldErrors.currentPassword) {
                          setPasswordFieldErrors((prev) => ({ ...prev, currentPassword: undefined }));
                        }
                      }}
                      placeholder="Current password"
                      trailingAction={
                        <button
                          type="button"
                          onClick={() => setShowCurrentPassword((prev) => !prev)}
                          aria-label={showCurrentPassword ? "Hide password" : "Show password"}
                          aria-pressed={showCurrentPassword}
                          className="min-h-8.5 min-w-8.5 inline-flex items-center justify-center rounded-md text-ink-muted hover:text-ink hover:bg-surface-subtle transition-colors"
                        >
                          {showCurrentPassword ? <FiEyeOff className="h-4 w-4" /> : <FiEye className="h-4 w-4" />}
                        </button>
                      }
                    />
                  </Field>

                  <Field
                    id="change-new-password"
                    label="New password"
                    required
                    error={passwordFieldErrors.newPassword}
                    helpText="8 to 72 characters."
                  >
                    <Input
                      id="change-new-password"
                      name="new_password"
                      type={showNewPassword ? "text" : "password"}
                      autoComplete="new-password"
                      required
                      leadingIcon={FiLock}
                      invalid={Boolean(passwordFieldErrors.newPassword)}
                      value={newPassword}
                      disabled={changingPassword}
                      onChange={(e) => {
                        setNewPassword(e.target.value);
                        if (passwordFieldErrors.newPassword) {
                          setPasswordFieldErrors((prev) => ({ ...prev, newPassword: undefined }));
                        }
                      }}
                      placeholder="New password"
                      trailingAction={
                        <button
                          type="button"
                          onClick={() => setShowNewPassword((prev) => !prev)}
                          aria-label={showNewPassword ? "Hide password" : "Show password"}
                          aria-pressed={showNewPassword}
                          className="min-h-8.5 min-w-8.5 inline-flex items-center justify-center rounded-md text-ink-muted hover:text-ink hover:bg-surface-subtle transition-colors"
                        >
                          {showNewPassword ? <FiEyeOff className="h-4 w-4" /> : <FiEye className="h-4 w-4" />}
                        </button>
                      }
                    />
                  </Field>

                  <Field
                    id="change-confirm-password"
                    label="Confirm new password"
                    required
                    error={passwordFieldErrors.confirmPassword}
                  >
                    <Input
                      id="change-confirm-password"
                      name="confirm_password"
                      type={showConfirmNewPassword ? "text" : "password"}
                      autoComplete="new-password"
                      required
                      leadingIcon={FiLock}
                      invalid={Boolean(passwordFieldErrors.confirmPassword)}
                      value={confirmNewPassword}
                      disabled={changingPassword}
                      onChange={(e) => {
                        setConfirmNewPassword(e.target.value);
                        if (passwordFieldErrors.confirmPassword) {
                          setPasswordFieldErrors((prev) => ({ ...prev, confirmPassword: undefined }));
                        }
                      }}
                      placeholder="Confirm new password"
                      trailingAction={
                        <button
                          type="button"
                          onClick={() => setShowConfirmNewPassword((prev) => !prev)}
                          aria-label={showConfirmNewPassword ? "Hide password" : "Show password"}
                          aria-pressed={showConfirmNewPassword}
                          className="min-h-8.5 min-w-8.5 inline-flex items-center justify-center rounded-md text-ink-muted hover:text-ink hover:bg-surface-subtle transition-colors"
                        >
                          {showConfirmNewPassword ? <FiEyeOff className="h-4 w-4" /> : <FiEye className="h-4 w-4" />}
                        </button>
                      }
                    />
                  </Field>
                </div>

                <div className="flex justify-end">
                  <Button
                    type="submit"
                    variant="secondary"
                    loading={changingPassword}
                    loadingLabel="Updating password..."
                  >
                    Update password
                  </Button>
                </div>
              </form>
            ) : (
              <p className="text-xs text-ink-secondary">
                If you want to add password sign-in later, sign out and use Forgot Password on the sign-in page with{" "}
                <span className="font-semibold text-ink">{security.email}</span>.
              </p>
            )}
          </section>

          <section
            className="surface-card border-danger-border/70 p-6 space-y-4"
            aria-labelledby="delete-account-heading"
          >
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div className="space-y-1">
                <h2 id="delete-account-heading" className="text-base font-semibold text-danger-text">
                  Delete account
                </h2>
                <p className="text-xs text-ink-muted max-w-2xl leading-relaxed">
                  Permanently delete your account, revoke all active sessions, remove organization memberships, and erase your personal account details.
                </p>
              </div>
              <Button
                type="button"
                variant="danger"
                disabled={ownedOrganizations.length > 0}
                onClick={() => {
                  setDeleteError("");
                  setDeleteChallenge(null);
                  setDeleteDialogOpen(true);
                }}
                className="shrink-0"
              >
                <FiTrash2 className="h-4 w-4" aria-hidden="true" />
                <span>Delete account</span>
              </Button>
            </div>

            {ownedOrganizations.length > 0 && (
              <GlobalNoticeBanner
                variant="warning"
                title="Transfer or delete owned organizations first"
                message={`You are currently the Owner of ${ownedOrganizations.map((org) => org.name).join(", ")}. Transfer ownership or delete each owned organization before deleting your account.`}
                action={
                  <Link
                    to="/organization"
                    className="inline-flex items-center font-semibold text-xs underline underline-offset-2"
                  >
                    Manage organizations
                  </Link>
                }
              />
            )}
          </section>
        </div>
      ) : null}

      {deleteDialogOpen && security && (
        <DeleteAccountDialog
          key={`delete-account-${security.email}`}
          open
          email={security.email}
          hasPassword={security.has_password}
          submitting={deletingAccount}
          requestingOtp={requestingDeleteOtp}
          challenge={deleteChallenge}
          serverError={deleteError}
          onRequestOtp={handleRequestDeleteOtp}
          onConfirm={handleConfirmDeleteAccount}
          onClose={() => {
            if (!deletingAccount && !requestingDeleteOtp) {
              setDeleteDialogOpen(false);
              setDeleteChallenge(null);
              setDeleteError("");
            }
          }}
        />
      )}
    </div>
  );
}
