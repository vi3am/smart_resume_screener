import RiveIllustration from "./RiveIllustration.jsx";

export default function EmptyState({
  icon,
  title,
  description,
  action,
  rivePreset,
  riveSrc,
  riveStateMachine,
  riveClassName,
  className = "",
}) {
  const Icon = icon;

  const iconFallback = Icon ? (
    <span
      className="h-12 w-12 rounded-2xl bg-surface-subtle border border-line text-ink-secondary shadow-2xs flex items-center justify-center mb-3.5 transition-transform duration-150 group-hover:scale-105 group-hover:border-line-strong"
      aria-hidden="true"
    >
      <Icon className="h-5 w-5" />
    </span>
  ) : null;

  const useRiveSlot = Boolean(rivePreset || riveSrc);

  return (
    <div
      className={`group surface-card p-7 sm:p-10 text-center flex flex-col items-center ${className}`.trim()}
    >
      {useRiveSlot ? (
        <div className="mb-3.5 flex items-center justify-center">
          <RiveIllustration
            preset={rivePreset}
            src={riveSrc}
            stateMachine={riveStateMachine}
            className={riveClassName}
            fallback={
              iconFallback ? (
                <span className="h-12 w-12 rounded-2xl bg-surface-subtle border border-line text-ink-secondary shadow-2xs flex items-center justify-center transition-transform duration-150 group-hover:scale-105 group-hover:border-line-strong" aria-hidden="true">
                  <Icon className="h-5 w-5" />
                </span>
              ) : null
            }
          />
        </div>
      ) : (
        iconFallback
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
