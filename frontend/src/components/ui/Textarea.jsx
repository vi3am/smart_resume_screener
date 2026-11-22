export default function Textarea({
  id,
  invalid = false,
  rows = 6,
  className = "",
  ref,
  ...rest
}) {
  const borderClasses = invalid
    ? "border-danger-text"
    : "border-line-control hover:border-line-control-hover";

  return (
    <textarea
      ref={ref}
      id={id}
      rows={rows}
      aria-invalid={invalid || undefined}
      className={[
        "control-input w-full rounded-lg border bg-surface px-3.5 py-2.5 text-base sm:text-sm text-ink leading-relaxed",
        "placeholder:text-ink-muted resize-y",
        "disabled:bg-surface-subtle disabled:text-ink-muted disabled:cursor-not-allowed disabled:shadow-none",
        borderClasses,
        className,
      ]
        .filter(Boolean)
        .join(" ")}
      {...rest}
    />
  );
}
