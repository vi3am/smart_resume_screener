import { useEffect, useId, useRef } from "react";
import { FiX } from "react-icons/fi";

const FOCUSABLE_SELECTOR = [
  'a[href]:not([tabindex="-1"])',
  'button:not(:disabled):not([tabindex="-1"])',
  'select:not(:disabled):not([tabindex="-1"])',
  'input:not(:disabled):not([tabindex="-1"])',
  'textarea:not(:disabled):not([tabindex="-1"])',
  '[tabindex]:not([tabindex="-1"])',
].join(", ");

export default function OrganizationDialogFrame({
  open,
  title,
  description,
  icon,
  tone = "neutral",
  busy = false,
  initialFocusRef,
  onClose,
  children,
}) {
  const titleId = useId();
  const descriptionId = useId();
  const dialogRef = useRef(null);
  const closeButtonRef = useRef(null);
  const busyRef = useRef(busy);
  const onCloseRef = useRef(onClose);
  const initialFocusRefLatest = useRef(initialFocusRef);
  const Icon = icon;

  useEffect(() => {
    busyRef.current = busy;
    onCloseRef.current = onClose;
    initialFocusRefLatest.current = initialFocusRef;
  });

  useEffect(() => {
    if (!open) return undefined;

    const previouslyFocused = document.activeElement;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const focusTarget = initialFocusRefLatest.current?.current ?? closeButtonRef.current;
    focusTarget?.focus();

    function handleKeyDown(event) {
      if (event.key === "Escape") {
        if (!busyRef.current) {
          event.preventDefault();
          onCloseRef.current?.();
        }
        return;
      }

      if (event.key !== "Tab" || !dialogRef.current) return;

      const focusable = Array.from(
        dialogRef.current.querySelectorAll(FOCUSABLE_SELECTOR),
      );
      if (focusable.length === 0) return;

      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const active = document.activeElement;

      if (event.shiftKey) {
        if (active === first || !dialogRef.current.contains(active)) {
          event.preventDefault();
          last.focus();
        }
      } else if (active === last || !dialogRef.current.contains(active)) {
        event.preventDefault();
        first.focus();
      }
    }

    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.body.style.overflow = previousOverflow;
      document.removeEventListener("keydown", handleKeyDown);
      if (previouslyFocused && typeof previouslyFocused.focus === "function") {
        previouslyFocused.focus();
      }
    };
  }, [open]);

  if (!open) return null;

  const iconToneClass = {
    brand: "bg-brand-soft border-brand-border text-brand",
    warning: "bg-warning-bg border-warning-border text-warning-text",
    danger: "bg-danger-bg border-danger-border text-danger-text",
    neutral: "bg-surface-subtle border-line text-ink-secondary",
  }[tone] ?? "bg-surface-subtle border-line text-ink-secondary";

  return (
    <div
      className="fixed inset-0 z-[var(--z-modal)] flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
      aria-describedby={description ? descriptionId : undefined}
    >
      <div
        className="modal-backdrop fixed inset-0 bg-slate-900/45 backdrop-blur-[2px]"
        aria-hidden="true"
        onClick={() => {
          if (!busy) onClose?.();
        }}
      />

      <div
        ref={dialogRef}
        className="modal-panel relative z-10 w-full max-w-lg surface-card p-5 sm:p-6 shadow-[var(--shadow-modal)] space-y-4 max-h-[90dvh] overflow-y-auto"
      >
        <div className="flex items-start gap-3">
          {Icon && (
            <span
              className={`h-10 w-10 rounded-lg border flex items-center justify-center shrink-0 ${iconToneClass}`}
              aria-hidden="true"
            >
              <Icon className="h-5 w-5" />
            </span>
          )}
          <div className="min-w-0 flex-1">
            <h2 id={titleId} className="text-base font-bold text-ink break-words">
              {title}
            </h2>
            {description && (
              <p
                id={descriptionId}
                className="mt-1 text-sm text-ink-secondary leading-relaxed"
              >
                {description}
              </p>
            )}
          </div>
          <button
            ref={closeButtonRef}
            type="button"
            disabled={busy}
            onClick={() => onClose?.()}
            aria-label="Close dialog"
            className="min-h-10 min-w-10 -mr-2 -mt-2 inline-flex items-center justify-center rounded-md text-ink-muted hover:text-ink hover:bg-surface-subtle transition-colors shrink-0 disabled:opacity-50"
          >
            <FiX className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        {children}
      </div>
    </div>
  );
}
