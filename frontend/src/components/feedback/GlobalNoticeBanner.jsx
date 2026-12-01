import {
  LuCircleAlert,
  LuCircleCheck,
  LuInfo,
  LuTriangleAlert,
  LuX,
} from "react-icons/lu";

const VARIANT_STYLES = {
  error: {
    container: "bg-[#fffafa] border-[#f5c2c7]",
    iconWrap: "bg-[#fef2f2] border-[#fecaca] text-[#dc2626]",
    Icon: LuCircleAlert,
  },
  warning: {
    container: "bg-[#fffdf7] border-[#f6d88b]",
    iconWrap: "bg-[#fffbeb] border-[#fde68a] text-[#b45309]",
    Icon: LuTriangleAlert,
  },
  info: {
    container: "bg-[#fafaf8] border-[#e6e6e1]",
    iconWrap: "bg-[#f2f2ee] border-[#e6e6e1] text-[#111111]",
    Icon: LuInfo,
  },
  success: {
    container: "bg-[#f7fdf9] border-[#a7f3d0]",
    iconWrap: "bg-[#ecfdf5] border-[#a7f3d0] text-[#059669]",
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
      className={`rounded-[14px] border px-4 py-3.5 shadow-[0_2px_10px_-4px_rgba(17,17,17,0.06)] flex items-start gap-3 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#111111] ${container}`}
    >
      <span
        className={`h-8 w-8 rounded-[10px] border flex items-center justify-center shrink-0 ${iconWrap}`}
        aria-hidden="true"
      >
        <Icon className="h-4 w-4" />
      </span>

      <div className="min-w-0 flex-1 pt-0.5">
        {title && (
          <p className="text-[13.5px] font-semibold text-[#111111] leading-snug">
            {title}
          </p>
        )}
        {message && (
          <p
            className={`${
              title
                ? "mt-0.5 text-[13px] text-[#595959]"
                : "text-[13px] font-medium text-[#111111]"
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
          className="h-8 w-8 -mr-1 inline-flex items-center justify-center rounded-full text-[#6b6b6b] hover:text-[#111111] hover:bg-black/5 transition-colors shrink-0"
        >
          <LuX className="h-4 w-4" aria-hidden="true" />
        </button>
      )}
    </div>
  );
}
