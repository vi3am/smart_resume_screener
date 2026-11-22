export default function Input({
  id,
  leadingIcon,
  trailingAction,
  invalid = false,
  className = "",
  ref,
  ...rest
}) {
  const LeadingIcon = leadingIcon;
  const paddingLeft = LeadingIcon ? "pl-10" : "pl-3.5";
  const paddingRight = trailingAction ? "pr-11" : "pr-3.5";
  const borderClasses = invalid
    ? "border-danger-text"
    : "border-line-control hover:border-line-control-hover";

  return (
    <div className="relative">
      {LeadingIcon && (
        <LeadingIcon
          className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-ink-muted"
          aria-hidden="true"
        />
      )}
      <input
        ref={ref}
        id={id}
        aria-invalid={invalid || undefined}
        className={[
          "control-input w-full min-h-10 sm:min-h-9.5 rounded-lg border bg-surface py-2 text-base sm:text-sm text-ink",
          "placeholder:text-ink-muted",
          "disabled:bg-surface-subtle disabled:text-ink-muted disabled:cursor-not-allowed disabled:shadow-none",
          paddingLeft,
          paddingRight,
          borderClasses,
          className,
        ]
          .filter(Boolean)
          .join(" ")}
        {...rest}
      />
      {trailingAction && (
        <div className="absolute right-1 top-1/2 -translate-y-1/2 flex items-center">
          {trailingAction}
        </div>
      )}
    </div>
  );
}
