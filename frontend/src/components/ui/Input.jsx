export default function Input({
  id,
  leadingIcon,
  trailingAction,
  invalid = false,
  rounded = "default",
  className = "",
  ref,
  ...rest
}) {
  const LeadingIcon = leadingIcon;
  const isPill = rounded === "pill";
  const paddingLeft = isPill
    ? (LeadingIcon ? "pl-11" : "pl-4.5")
    : (LeadingIcon ? "pl-10" : "pl-3.5");
  const paddingRight = isPill
    ? (trailingAction ? "pr-12" : "pr-4.5")
    : (trailingAction ? "pr-11" : "pr-3.5");
  const shapeClasses = isPill
    ? "min-h-11 rounded-full py-2.5"
    : "min-h-10 sm:min-h-9.5 rounded-lg py-2";
  const borderClasses = invalid
    ? "border-danger-text"
    : "border-line-control hover:border-line-control-hover";

  return (
    <div className="relative">
      {LeadingIcon && (
        <LeadingIcon
          className={`pointer-events-none absolute ${isPill ? "left-4" : "left-3"} top-1/2 -translate-y-1/2 h-4 w-4 text-ink-muted`}
          aria-hidden="true"
        />
      )}
      <input
        ref={ref}
        id={id}
        aria-invalid={invalid || undefined}
        className={[
          "control-input w-full border bg-surface text-base sm:text-sm text-ink",
          "placeholder:text-ink-muted",
          "disabled:bg-surface-subtle disabled:text-ink-muted disabled:cursor-not-allowed disabled:shadow-none",
          shapeClasses,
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
        <div className={`absolute ${isPill ? "right-1.5" : "right-1"} top-1/2 -translate-y-1/2 flex items-center`}>
          {trailingAction}
        </div>
      )}
    </div>
  );
}
