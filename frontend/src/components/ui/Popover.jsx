import { useCallback, useEffect, useId, useRef, useState } from "react";

/**
 * Accessible click-triggered Popover / Toggletip primitive.
 * - Binds aria-expanded, aria-controls, and aria-haspopup="dialog" on the trigger.
 * - Closes on Escape or outside click, restoring focus to the trigger.
 * - Anchors transform-origin to the trigger side and respects prefers-reduced-motion.
 */
export default function Popover({
  trigger,
  triggerAriaLabel,
  triggerClassName = "",
  align = "left",
  maxWidthClass = "max-w-[288px]",
  panelClassName = "",
  panelRole = "dialog",
  panelAriaLabel,
  open: controlledOpen,
  onOpenChange,
  children,
}) {
  const [uncontrolledOpen, setUncontrolledOpen] = useState(false);
  const [focusRestoreTick, setFocusRestoreTick] = useState(0);
  const isControlled = typeof controlledOpen === "boolean";
  const open = isControlled ? controlledOpen : uncontrolledOpen;

  const panelId = useId();
  const containerRef = useRef(null);
  const triggerRef = useRef(null);

  const setOpen = useCallback(
    (nextOpen) => {
      if (!isControlled) {
        setUncontrolledOpen(nextOpen);
      }
      onOpenChange?.(nextOpen);
    },
    [isControlled, onOpenChange],
  );

  const handleClose = useCallback(() => {
    setOpen(false);
    setFocusRestoreTick((t) => t + 1);
  }, [setOpen]);

  useEffect(() => {
    if (focusRestoreTick > 0) {
      triggerRef.current?.focus();
    }
  }, [focusRestoreTick]);

  useEffect(() => {
    if (!open) return undefined;

    function handlePointerDown(event) {
      if (containerRef.current && !containerRef.current.contains(event.target)) {
        setOpen(false);
      }
    }

    function handleKeyDown(event) {
      if (event.key === "Escape") {
        event.stopPropagation();
        setOpen(false);
        triggerRef.current?.focus();
      }
    }

    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [open, setOpen]);

  const alignClass =
    align === "right"
      ? "right-0 origin-top-right"
      : "left-0 origin-top-left";

  return (
    <div ref={containerRef} className="relative inline-flex">
      <button
        ref={triggerRef}
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        aria-haspopup="dialog"
        aria-label={triggerAriaLabel}
        onClick={() => setOpen(!open)}
        className={triggerClassName}
      >
        {typeof trigger === "function" ? trigger({ open }) : trigger}
      </button>

      {open && (
        <div
          id={panelId}
          role={panelRole}
          aria-label={panelAriaLabel || triggerAriaLabel}
          className={`absolute top-full mt-2 z-[var(--z-popover,45)] rounded-[14px] border border-line bg-surface p-3.5 text-left text-xs text-ink shadow-[var(--shadow-dropdown)] motion-safe:transition-[opacity,transform] motion-safe:duration-150 motion-safe:ease-[var(--ease-out)] ${alignClass} ${maxWidthClass} ${panelClassName}`}
        >
          {typeof children === "function"
            ? children({ close: handleClose })
            : children}
        </div>
      )}
    </div>
  );
}
