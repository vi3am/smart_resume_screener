const VARIANT_CLASSES = {
  primary:
    "bg-[#0f172a] text-white border border-[#0f172a] shadow-[0_6px_18px_-4px_rgba(15,23,42,0.28)] hover:bg-[#1e293b] hover:border-[#1e293b] hover:enabled:-translate-y-px active:bg-[#020617] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand",
  secondary:
    "bg-surface text-ink border border-line-control shadow-[var(--shadow-control)] hover:bg-surface-subtle hover:border-line-control-hover active:bg-surface-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand",
  ghost:
    "bg-transparent text-ink-secondary border border-transparent hover:bg-surface-subtle hover:text-ink active:bg-surface-subtle focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand",
  danger:
    "bg-[#de5555] text-white border border-[#de5555] shadow-[var(--shadow-control)] hover:bg-[#c94444] hover:border-[#c94444] active:bg-[#b53838] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#de5555]",
};

const SIZE_CLASSES = {
  sm: "min-h-8.5 px-3.5 py-1.5 text-xs gap-1.5 rounded-full",
  md: "min-h-10 sm:min-h-9.5 px-4 py-2 text-sm gap-2 rounded-full",
  lg: "min-h-11 px-5 py-2.5 text-sm gap-2 rounded-full",
  icon: "min-h-10 min-w-10 sm:min-h-9 sm:min-w-9 p-2 rounded-lg",
};

export default function Button({
  as: Component = "button",
  variant = "primary",
  size = "md",
  type = "button",
  loading = false,
  loadingLabel,
  disabled = false,
  className = "",
  children,
  ref,
  ...rest
}) {
  const isDisabled = disabled || loading;
  const variantClass = VARIANT_CLASSES[variant] ?? VARIANT_CLASSES.primary;
  const sizeClass = SIZE_CLASSES[size] ?? SIZE_CLASSES.md;
  const classes = [
    "inline-flex items-center justify-center font-medium select-none",
    "transition-[background-color,border-color,color,box-shadow,transform] duration-150 ease-[var(--ease-out)]",
    "active:enabled:scale-[0.98]",
    "disabled:opacity-55 disabled:cursor-not-allowed",
    variantClass,
    sizeClass,
    className,
  ]
    .filter(Boolean)
    .join(" ");

  const spinner = loading ? (
    <span
      className="h-4 w-4 rounded-full border-2 border-current border-t-transparent animate-spin shrink-0"
      aria-hidden="true"
    />
  ) : null;

  const content = (
    <>
      {spinner}
      {loading && loadingLabel ? loadingLabel : children}
    </>
  );

  if (Component === "button") {
    return (
      <button
        ref={ref}
        type={type}
        disabled={isDisabled}
        aria-busy={loading || undefined}
        className={classes}
        {...rest}
      >
        {content}
      </button>
    );
  }

  return (
    <Component
      ref={ref}
      aria-disabled={isDisabled || undefined}
      aria-busy={loading || undefined}
      className={`${classes}${isDisabled ? " opacity-55 pointer-events-none" : ""}`}
      {...rest}
    >
      {content}
    </Component>
  );
}
