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
      className="h-12 w-12 rounded-[14px] bg-[#f7f7f5] border border-[#e6e6e1] text-[#111111] flex items-center justify-center mb-4 transition-transform duration-150 group-hover:scale-105 group-hover:border-[#d0d0c9]"
      aria-hidden="true"
    >
      <Icon className="h-5 w-5" />
    </span>
  ) : null;

  const useRiveSlot = Boolean(rivePreset || riveSrc);

  return (
    <div
      className={`group surface-card rounded-[18px] p-8 sm:p-11 text-center flex flex-col items-center ${className}`.trim()}
    >
      {useRiveSlot ? (
        <div className="mb-4 flex items-center justify-center">
          <RiveIllustration
            preset={rivePreset}
            src={riveSrc}
            stateMachine={riveStateMachine}
            className={riveClassName}
            fallback={
              iconFallback ? (
                <span
                  className="h-12 w-12 rounded-[14px] bg-[#f7f7f5] border border-[#e6e6e1] text-[#111111] flex items-center justify-center transition-transform duration-150 group-hover:scale-105 group-hover:border-[#d0d0c9]"
                  aria-hidden="true"
                >
                  <Icon className="h-5 w-5" />
                </span>
              ) : null
            }
          />
        </div>
      ) : (
        iconFallback
      )}
      <h2 className="text-[15px] font-semibold text-[#111111]">{title}</h2>
      {description && (
        <p className="text-[13px] text-[#6b6b6b] mt-1.5 max-w-md leading-relaxed">
          {description}
        </p>
      )}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}
