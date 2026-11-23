import { useEffect, useRef, useState } from "react";
import { FiArrowLeft, FiArrowRight, FiKey, FiRefreshCw } from "react-icons/fi";
import Button from "../ui/Button.jsx";
import Field from "../ui/Field.jsx";
import Input from "../ui/Input.jsx";

export default function OtpVerificationStep({
  idPrefix = "otp",
  emailLabel,
  title = "Check your email",
  description,
  code,
  onCodeChange,
  error,
  submitting = false,
  resending = false,
  cooldownSeconds = 60,
  cooldownUntil = 0,
  onSubmit,
  onResend,
  onBack,
  submitLabel = "Verify & continue",
  backLabel = "Back",
}) {
  const inputRef = useRef(null);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  useEffect(() => {
    if (!cooldownUntil || cooldownUntil <= Date.now()) {
      return undefined;
    }
    const intervalId = window.setInterval(() => {
      const current = Date.now();
      setNow(current);
      if (current >= cooldownUntil) {
        window.clearInterval(intervalId);
      }
    }, 1000);
    return () => window.clearInterval(intervalId);
  }, [cooldownUntil]);

  const rawRemaining = cooldownUntil > now ? Math.ceil((cooldownUntil - now) / 1000) : 0;
  const remainingSeconds =
    cooldownSeconds > 0 ? Math.min(cooldownSeconds, Math.max(0, rawRemaining)) : 0;

  const inputId = `${idPrefix}-otp-code`;

  return (
    <form onSubmit={onSubmit} className="space-y-4" noValidate>
      <div className="rounded-2xl border border-line bg-surface-subtle/70 px-4 py-3 text-xs text-ink-secondary leading-relaxed">
        <p className="font-semibold text-ink">{title}</p>
        <p className="mt-0.5">
          {description || (
            <>
              We sent a 6-digit verification code to{" "}
              <span className="font-medium text-ink wrap-anywhere">{emailLabel}</span>.
            </>
          )}
        </p>
      </div>

      <Field
        id={inputId}
        label="6-digit verification code"
        required
        helpText="Enter the code from your email (or backend terminal if EMAIL_PROVIDER=console)."
        error={error}
      >
        <Input
          ref={inputRef}
          id={inputId}
          name="otp_code"
          type="text"
          inputMode="numeric"
          autoComplete="one-time-code"
          maxLength={6}
          required
          leadingIcon={FiKey}
          invalid={Boolean(error)}
          aria-describedby={error ? `${inputId}-help ${inputId}-error` : `${inputId}-help`}
          value={code}
          onChange={(event) => {
            const digitsOnly = event.target.value.replace(/\D/g, "").slice(0, 6);
            onCodeChange?.(digitsOnly);
          }}
          placeholder="000000"
          className="font-mono tracking-[0.35em] text-center"
        />
      </Field>

      <div className="kd-glow-wrap w-full">
        <Button
          type="submit"
          size="lg"
          loading={submitting}
          loadingLabel="Verifying..."
          className="w-full"
        >
          <span>{submitLabel}</span>
          <FiArrowRight className="h-4 w-4" aria-hidden="true" />
        </Button>
      </div>

      <div className="flex items-center justify-between gap-2 pt-1 text-xs">
        <button
          type="button"
          onClick={onBack}
          disabled={submitting || resending}
          className="inline-flex items-center gap-1.5 font-medium text-ink-muted hover:text-ink transition-colors disabled:opacity-50"
        >
          <FiArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          <span>{backLabel}</span>
        </button>

        <button
          type="button"
          onClick={onResend}
          disabled={submitting || resending || remainingSeconds > 0}
          className="inline-flex items-center gap-1.5 font-semibold text-ink hover:text-ink-secondary disabled:text-ink-muted disabled:cursor-not-allowed transition-colors"
        >
          <FiRefreshCw
            className={`h-3.5 w-3.5 ${resending ? "animate-spin" : ""}`}
            aria-hidden="true"
          />
          <span>
            {resending
              ? "Sending..."
              : remainingSeconds > 0
                ? `Resend in ${remainingSeconds}s`
                : "Resend code"}
          </span>
        </button>
      </div>
    </form>
  );
}
