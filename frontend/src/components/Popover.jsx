import { useEffect, useId, useRef, useState } from "react";

/**
 * Non-modal details popover (shape-plan 2.6 behaviour).
 * - The trigger is a real button with aria-expanded / aria-controls; click, Enter or Space opens it.
 * - On open, focus moves to the popover heading; Esc, the close button or a click outside closes it,
 *   and focus returns to the trigger (except on an outside click, which keeps the user's new focus).
 * - Below 640px the panel is a bottom sheet (CSS: .popover-panel at small widths).
 * `placement`: "below" (default) or "side" (opens to the right of the trigger, used in the sidebar).
 */
export default function Popover({
  title,
  triggerContent,
  triggerClassName = "",
  triggerLabel,
  placement = "below",
  className = "",
  children,
}) {
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const titleId = useId();
  const hostRef = useRef(null);
  const triggerRef = useRef(null);
  const headingRef = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    headingRef.current?.focus({ preventScroll: true });

    function onKey(event) {
      if (event.key === "Escape") {
        // Handled here first (capture phase), so an enclosing sheet does not close too.
        event.preventDefault();
        setOpen(false);
        triggerRef.current?.focus();
      }
    }
    function onPointer(event) {
      if (hostRef.current && !hostRef.current.contains(event.target)) setOpen(false);
    }
    document.addEventListener("keydown", onKey, true);
    document.addEventListener("pointerdown", onPointer);
    return () => {
      document.removeEventListener("keydown", onKey, true);
      document.removeEventListener("pointerdown", onPointer);
    };
  }, [open]);

  function close() {
    setOpen(false);
    triggerRef.current?.focus();
  }

  return (
    <div className={`popover-host ${className}`} ref={hostRef}>
      <button
        type="button"
        ref={triggerRef}
        className={triggerClassName}
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={triggerLabel}
        onClick={() => setOpen((value) => !value)}
      >
        {triggerContent}
      </button>
      <div
        id={panelId}
        className={`popover-panel popover-${placement}`}
        role="dialog"
        aria-modal="false"
        aria-labelledby={titleId}
        hidden={!open}
      >
        <button type="button" className="popover-close" onClick={close} aria-label="Close">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
            <path d="M6 6l12 12M18 6L6 18" strokeLinecap="round" />
          </svg>
        </button>
        <h2 id={titleId} className="popover-title" tabIndex={-1} ref={headingRef}>
          {title}
        </h2>
        <div className="popover-body">{children}</div>
      </div>
    </div>
  );
}
