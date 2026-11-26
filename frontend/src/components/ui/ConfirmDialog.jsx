import { useEffect, useId, useRef } from "react";
import { FiAlertTriangle, FiX } from "react-icons/fi";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Button from "./Button.jsx";

const FOCUSABLE_SELECTOR = [
  'a[href]:not([tabindex="-1"])',
  'button:not(:disabled):not([tabindex="-1"])',
  'select:not(:disabled):not([tabindex="-1"])',
  'input:not(:disabled):not([tabindex="-1"])',
  'textarea:not(:disabled):not([tabindex="-1"])',
  '[tabindex]:not([tabindex="-1"])',
].join(", ");

export default function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel = "Confirm",
  confirmLoadingLabel = "Working...",
  cancelLabel = "Cancel",
  variant = "danger",
  loading = false,
  error = "",
  onConfirm,
  onCancel,
}) {
  const titleId = useId();
  const descriptionId = useId();
  const dialogRef = useRef(null);
  const cancelButtonRef = useRef(null);
  const loadingRef = useRef(loading);
  const onCancelRef = useRef(onCancel);

  useEffect(() => {
    loadingRef.current = loading;
    onCancelRef.current = onCancel;
  });

  useEffect(() => {
    if (!open) return undefined;

    const previouslyFocused = document.activeElement;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    cancelButtonRef.current?.focus();

    function handleKeyDown(event) {
      if (event.key === "Escape") {
        if (!loadingRef.current) {
          event.preventDefault();
          onCancelRef.current?.();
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
          if (!loading) onCancel?.();
        }}
      />

      <div
        ref={dialogRef}
        className="modal-panel relative z-10 w-full max-w-md surface-card p-6 shadow-[var(--shadow-modal)] space-y-4"
      >
        <div className="flex items-start gap-3">
          {variant === "danger" && (
            <span
              className="h-10 w-10 rounded-lg bg-danger-bg border border-danger-border text-danger-text flex items-center justify-center shrink-0"
              aria-hidden="true"
            >
              <FiAlertTriangle className="h-5 w-5" />
            </span>
          )}
          <div className="min-w-0 flex-1">
            <h2 id={titleId} className="text-base font-bold text-ink break-words">
              {title}
            </h2>
            {description && (
              <p
                id={descriptionId}
                className="mt-1.5 text-sm text-ink-secondary leading-relaxed"
              >
                {description}
              </p>
            )}
          </div>
          <button
            type="button"
            disabled={loading}
            onClick={() => onCancel?.()}
            aria-label="Close dialog"
            className="min-h-10 min-w-10 -mr-2 -mt-2 inline-flex items-center justify-center rounded-md text-ink-muted hover:text-ink hover:bg-surface-subtle transition-colors shrink-0 disabled:opacity-50"
          >
            <FiX className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        {error && (
          <GlobalNoticeBanner
            variant="error"
            title="Unable to complete action"
            message={error}
          />
        )}

        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2.5 pt-2">
          <Button
            ref={cancelButtonRef}
            type="button"
            variant="secondary"
            disabled={loading}
            onClick={() => onCancel?.()}
          >
            {cancelLabel}
          </Button>
          <Button
            type="button"
            variant={variant === "danger" ? "danger" : "primary"}
            loading={loading}
            loadingLabel={confirmLoadingLabel}
            onClick={() => onConfirm?.()}
          >
            {confirmLabel}
          </Button>
        </div>
      </div>
    </div>
  );
}
