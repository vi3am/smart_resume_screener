const VARIANT_CLASSES = {
  neutral: "bg-surface-subtle border-line text-ink-secondary",
  brand: "bg-brand-soft border-brand-border text-brand",
  info: "bg-info-bg border-info-border text-info-text",
  success: "bg-success-bg border-success-border text-success-text",
  warning: "bg-warning-bg border-warning-border text-warning-text",
  danger: "bg-danger-bg border-danger-border text-danger-text",
};

const DOT_CLASSES = {
  neutral: "bg-ink-muted",
  brand: "bg-brand",
  info: "bg-info-text",
  success: "bg-success-text",
  warning: "bg-warning-text",
  danger: "bg-danger-text",
};

export default function Badge({
  variant = "neutral",
  icon,
  iconClassName = "",
  dot = false,
  className = "",
  children,
}) {
  const Icon = icon;
  const variantClass = VARIANT_CLASSES[variant] ?? VARIANT_CLASSES.neutral;
  const dotClass = DOT_CLASSES[variant] ?? DOT_CLASSES.neutral;

  return (
    <span
      className={[
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium whitespace-nowrap leading-5",
        variantClass,
        className,
      ]
        .filter(Boolean)
        .join(" ")}
    >
      {Icon ? (
        <Icon
          className={["h-3.5 w-3.5 shrink-0", iconClassName].filter(Boolean).join(" ")}
          aria-hidden="true"
        />
      ) : dot ? (
        <span
          className={`h-1.5 w-1.5 rounded-full shrink-0 ${dotClass}`}
          aria-hidden="true"
        />
      ) : null}
      {children}
    </span>
  );
}
