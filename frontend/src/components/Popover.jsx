import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import Icon from "./Icon.jsx";
import { MARGIN, computeLayout, sameLayout } from "./popoverLayout.js";

const HOVER_OPEN_DELAY = 150; // the same timing as the D12 citation preview
const HOVER_CLOSE_DELAY = 200;

/**
 * Non-modal details popover (shape-plan 2.6 behaviour).
 * - The trigger is a real button with aria-expanded / aria-controls; click, Enter or Space opens it.
 * - On open, focus moves to the popover heading; Esc, the close button or a click outside closes it,
 *   and focus returns to the trigger (except on an outside click, which keeps the user's new focus).
 * - Viewport-aware: on a tablet or desktop the panel is placed where it fits whole (below, above or
 *   beside the trigger, clamped inside the window); when it fits nowhere anchored it is centred over a
 *   light backdrop with its own scroll. Reading it never needs a page scroll. It follows the trigger
 *   on scroll and resize.
 * - Below 640px the panel is a bottom sheet (CSS: .popover-panel at small widths).
 * `placement`: the preferred side, "below" (default) or "side" (beside the sidebar), or "inline"
 * (opens in the flow under the trigger; used inside the phone menu sheet).
 * `mountOnOpen`: the body mounts on each open, so an evidence visual plays once per open (X6).
 * `inline`: the host is a <span> and the panel is portalled to <body>, so the trigger can sit inside a
 * paragraph (the Ask claim markers).
 * `openOnHover`: a mouse pointer resting on the trigger opens it after 150 ms without moving focus, and
 * leaving trigger and panel closes it after 200 ms; a click keeps it open and moves focus in as usual.
 */
export default function Popover({
  title,
  triggerContent,
  triggerClassName = "",
  triggerLabel,
  placement = "below",
  className = "",
  mountOnOpen = false,
  inline = false,
  openOnHover = false,
  children,
}) {
  const [open, setOpen] = useState(false);
  const [layout, setLayout] = useState(null);
  const panelId = useId();
  const titleId = useId();
  const hostRef = useRef(null);
  const triggerRef = useRef(null);
  const panelRef = useRef(null);
  const headingRef = useRef(null);
  const hoverTimer = useRef(0);
  const byHover = useRef(false); // opened by hover and not clicked since: no focus move, closes on leave
  const openRef = useRef(open);
  openRef.current = open;

  const place = useCallback(() => {
    if (!triggerRef.current || !panelRef.current) return;
    const next = computeLayout(triggerRef.current, panelRef.current, placement);
    setLayout((prev) => (sameLayout(prev, next) ? prev : next));
  }, [placement]);

  // Placed before the first paint, so the panel never flashes in the wrong spot.
  useLayoutEffect(() => {
    if (open) place();
    else setLayout(null);
  }, [open, place]);

  useEffect(() => () => clearTimeout(hoverTimer.current), []);

  useEffect(() => {
    if (!open) return undefined;
    if (!byHover.current) headingRef.current?.focus({ preventScroll: true });

    function onKey(event) {
      if (event.key === "Escape") {
        // Handled here first (capture phase), so an enclosing sheet does not close too.
        event.preventDefault();
        setOpen(false);
        triggerRef.current?.focus();
      }
    }
    function onPointer(event) {
      if (hostRef.current?.contains(event.target) || panelRef.current?.contains(event.target)) return;
      setOpen(false);
    }
    // A link inside the panel that changes the hash (the judgment reader) hides the page this
    // popover belongs to, but the panel is portaled to <body>: close it.
    function onHash() {
      setOpen(false);
    }
    let frame = 0;
    function onMove() {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(place);
    }
    document.addEventListener("keydown", onKey, true);
    document.addEventListener("pointerdown", onPointer);
    window.addEventListener("resize", onMove);
    window.addEventListener("scroll", onMove, true);
    window.addEventListener("hashchange", onHash);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("hashchange", onHash);
      document.removeEventListener("keydown", onKey, true);
      document.removeEventListener("pointerdown", onPointer);
      window.removeEventListener("resize", onMove);
      window.removeEventListener("scroll", onMove, true);
    };
  }, [open, place]);

  function close() {
    setOpen(false);
    triggerRef.current?.focus();
  }

  function hover(next, delay) {
    clearTimeout(hoverTimer.current);
    hoverTimer.current = setTimeout(() => {
      if (next) {
        if (!openRef.current) byHover.current = true;
        setOpen(true);
      } else if (byHover.current) {
        setOpen(false);
      }
    }, delay);
  }

  function onTriggerClick() {
    clearTimeout(hoverTimer.current);
    if (open && byHover.current) {
      // Opened by hover: a click keeps it open and moves focus in, as a click-open would.
      byHover.current = false;
      headingRef.current?.focus({ preventScroll: true });
      return;
    }
    byHover.current = false;
    setOpen((value) => !value);
  }

  const hoverProps = openOnHover
    ? {
        onPointerEnter: (event) => event.pointerType === "mouse" && hover(true, HOVER_OPEN_DELAY),
        onPointerLeave: (event) => event.pointerType === "mouse" && hover(false, HOVER_CLOSE_DELAY),
      }
    : {};

  const centered = layout?.mode === "centered";
  const style = !layout
    ? undefined
    : centered
      ? { top: "50%", left: "50%", right: "auto", bottom: "auto", maxHeight: `calc(100vh - ${2 * MARGIN}px)` }
      : { top: layout.top, left: layout.left, right: "auto", bottom: "auto" };

  const Host = inline ? "span" : "div";
  const panel = (
    <>
      {open && centered && <div className="popover-backdrop" aria-hidden="true" onClick={close} />}
      <div
        id={panelId}
        ref={panelRef}
        className={`popover-panel popover-${placement}${layout ? ` popover-floating popover-${layout.mode}` : ""}`}
        role="dialog"
        aria-modal="false"
        aria-labelledby={titleId}
        hidden={!open}
        style={style}
        onPointerEnter={openOnHover ? () => clearTimeout(hoverTimer.current) : undefined}
        onPointerLeave={hoverProps.onPointerLeave}
      >
        <button type="button" className="popover-close" onClick={close} aria-label="Close">
          <Icon name="close" />
        </button>
        <h2 id={titleId} className="popover-title" tabIndex={-1} ref={headingRef}>
          {title}
        </h2>
        <div className="popover-body">{(!mountOnOpen || open) && children}</div>
      </div>
    </>
  );

  return (
    <Host className={`popover-host ${className}`} ref={hostRef}>
      <button
        type="button"
        ref={triggerRef}
        className={triggerClassName}
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={triggerLabel}
        onClick={onTriggerClick}
        {...hoverProps}
      >
        {triggerContent}
      </button>
      {inline ? createPortal(panel, document.body) : panel}
    </Host>
  );
}
