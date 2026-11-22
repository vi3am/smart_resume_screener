export default function EmptyState({
  icon,
  title,
  description,
  action,
  className = "",
}) {
  const Icon = icon;

  return (
    <div
      className={`surface-card p-7 sm:p-10 text-center flex flex-col items-center ${className}`.trim()}
    >
      {Icon && (
        <span
          className="h-11 w-11 rounded-xl bg-surface-subtle border border-line text-ink-secondary shadow-2xs flex items-center justify-center mb-3.5"
          aria-hidden="true"
        >
          <Icon className="h-5 w-5" />
        </span>
      )}
      <h2 className="text-base font-semibold text-ink">{title}</h2>
      {description && (
        <p className="text-sm text-ink-muted mt-1.5 max-w-md leading-relaxed">
          {description}
        </p>
      )}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}
