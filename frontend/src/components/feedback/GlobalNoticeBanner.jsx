import { FiAlertCircle, FiAlertTriangle, FiCheckCircle, FiInfo, FiX } from "react-icons/fi";

const VARIANT_STYLES = {
  error: {
    container: "bg-danger-bg border-danger-border text-danger-text",
    Icon: FiAlertCircle,
  },
  warning: {
    container: "bg-warning-bg border-warning-border text-warning-text",
    Icon: FiAlertTriangle,
  },
  info: {
    container: "bg-info-bg border-info-border text-info-text",
    Icon: FiInfo,
  },
  success: {
    container: "bg-success-bg border-success-border text-success-text",
    Icon: FiCheckCircle,
  },
};

export default function GlobalNoticeBanner({
  id,
  variant = "warning",
  title,
  message,
  action,
  onDismiss,
  tabIndex,
  ref,
}) {
  const { container, Icon } = VARIANT_STYLES[variant] ?? VARIANT_STYLES.warning;

  return (
    <div
      ref={ref}
      id={id}
      tabIndex={tabIndex}
      role={variant === "error" ? "alert" : "status"}
      aria-live={variant === "error" ? "assertive" : "polite"}
      className={`rounded-lg border px-4 py-3 text-sm flex items-start gap-3 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand ${container}`}
    >
      <Icon className="h-4 w-4 mt-0.5 shrink-0" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        {title && <p className="font-semibold leading-snug">{title}</p>}
        {message && (
          <p className={`${title ? "mt-0.5" : ""} leading-relaxed`}>
            {message}
          </p>
        )}
        {action && <div className="mt-2.5">{action}</div>}
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss notice"
          className="min-h-10 min-w-10 -mr-1.5 -mt-1.5 inline-flex items-center justify-center rounded-md hover:bg-black/5 transition-colors shrink-0"
        >
          <FiX className="h-4 w-4" aria-hidden="true" />
        </button>
      )}
    </div>
  );
}
