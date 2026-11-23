export default function PageHeader({
  title,
  description,
  action,
  badge,
  className = "",
}) {
  return (
    <section
      className={`flex flex-col sm:flex-row sm:items-start justify-between gap-4 ${className}`.trim()}
    >
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="text-2xl sm:text-[28px] font-medium text-ink tracking-[-0.03em]">{title}</h1>
          {badge}
        </div>
        {description && (
          <p className="text-sm text-ink-muted mt-1.5 max-w-2xl leading-relaxed">
            {description}
          </p>
        )}
      </div>

      {action && (
        <div className="flex flex-wrap items-center gap-2.5 shrink-0 sm:pt-0.5">
          {action}
        </div>
      )}
    </section>
  );
}
