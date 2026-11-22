import { FiChevronDown } from "react-icons/fi";

export default function Select({
  id,
  invalid = false,
  className = "",
  children,
  ref,
  ...rest
}) {
  const borderClasses = invalid
    ? "border-danger-text"
    : "border-line-control hover:border-line-control-hover";

  return (
    <div className="relative">
      <select
        ref={ref}
        id={id}
        aria-invalid={invalid || undefined}
        className={[
          "control-input w-full min-h-10 sm:min-h-9.5 appearance-none rounded-lg border bg-surface pl-3.5 pr-9 py-2 text-base sm:text-sm text-ink",
          "disabled:bg-surface-subtle disabled:text-ink-muted disabled:cursor-not-allowed disabled:shadow-none",
          borderClasses,
          className,
        ]
          .filter(Boolean)
          .join(" ")}
        {...rest}
      >
        {children}
      </select>
      <FiChevronDown
        className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 h-4 w-4 text-ink-muted"
        aria-hidden="true"
      />
    </div>
  );
}
