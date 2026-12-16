import {
  LuCircleAlert,
  LuCircleCheck,
  LuInfo,
  LuTriangleAlert,
  LuX,
} from "react-icons/lu";

const VARIANT_STYLES = {
  error: {
    container: "bg-danger-bg border-danger-border",
    iconWrap: "bg-[#dc2626]/10 border-danger-border text-danger-text",
    Icon: LuCircleAlert,
  },
  warning: {
    container: "bg-warning-bg border-warning-border",
    iconWrap: "bg-[#f59e0b]/12 border-warning-border text-warning-text",
    Icon: LuTriangleAlert,
  },
  info: {
    container: "bg-info-bg border-info-border",
    iconWrap: "bg-[#0f172a]/8 border-info-border text-info-text",
    Icon: LuInfo,
  },
  success: {
    container: "bg-success-bg border-success-border",
    iconWrap: "bg-[#059669]/10 border-success-border text-success-text",
    Icon: LuCircleCheck,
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
  const { container, iconWrap, Icon } =
    VARIANT_STYLES[variant] ?? VARIANT_STYLES.warning;

  return (
    <div
      ref={ref}
      id={id}
      tabIndex={tabIndex}
      role={variant === "error" ? "alert" : "status"}
      aria-live={variant === "error" ? "assertive" : "polite"}
      className={`rounded-[14px] border px-4 py-3.5 shadow-[var(--shadow-sm)] flex items-start gap-3 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand ${container}`}
    >
      <span
        className={`h-8 w-8 rounded-[10px] border flex items-center justify-center shrink-0 ${iconWrap}`}
        aria-hidden="true"
      >
        <Icon className="h-4 w-4" />
      </span>

      <div className="min-w-0 flex-1 pt-0.5">
        {title && (
          <p className="text-[13.5px] font-semibold text-ink leading-snug">
            {title}
          </p>
        )}
        {message && (
          <p
            className={`${
              title
                ? "mt-0.5 text-[13px] text-ink-secondary"
                : "text-[13px] font-medium text-ink"
            } leading-relaxed wrap-anywhere`}
          >
            {message}
          </p>
        )}
        {action && <div className="mt-3">{action}</div>}
      </div>

      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss notice"
          className="h-8 w-8 -mr-1 inline-flex items-center justify-center rounded-full text-ink-muted hover:text-ink hover:bg-black/5 transition-colors shrink-0"
        >
          <LuX className="h-4 w-4" aria-hidden="true" />
        </button>
      )}
    </div>
  );
}
