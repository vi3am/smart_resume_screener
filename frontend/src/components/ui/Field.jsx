import { LuCircleAlert } from "react-icons/lu";

export default function Field({
  id,
  label,
  optional = false,
  required = false,
  helpText,
  error,
  className = "",
  children,
}) {
  const helpId = helpText ? `${id}-help` : undefined;
  const errorId = error ? `${id}-error` : undefined;

  return (
    <div className={className}>
      {label && (
        <label
          htmlFor={id}
          className="block text-xs font-semibold text-ink-secondary mb-1.5"
        >
          {label}
          {optional && (
            <span className="font-normal text-ink-muted"> (optional)</span>
          )}
          {required && !optional && (
            <>
              <span className="text-danger-text ml-0.5" aria-hidden="true">
                *
              </span>
              <span className="sr-only"> (required)</span>
            </>
          )}
        </label>
      )}
      {children}
      {helpText && (
        <p id={helpId} className="mt-1.5 text-xs text-ink-muted leading-snug">
          {helpText}
        </p>
      )}
      {error && (
        <p
          id={errorId}
          role="alert"
          className="mt-1.5 flex items-start gap-1.5 text-xs font-medium text-[#b91c1c] leading-snug"
        >
          <LuCircleAlert className="h-3.5 w-3.5 mt-0.5 shrink-0" aria-hidden="true" />
          <span>{error}</span>
        </p>
      )}
    </div>
  );
}
