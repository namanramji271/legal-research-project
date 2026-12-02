import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import Icon from "./Icon.jsx";

const MARGIN = 12; // never closer than this to the window edge
const GAP = 8; // between the trigger and the panel
const PHONE = "(max-width: 639px)";

/**
 * Where the panel goes on a tablet or desktop: anchored where it fits whole (in `placement` order),
 * clamped inside the window; if it fits nowhere anchored, centred in the window with its own scroll.
 * Returns null for a phone (the CSS bottom sheet) and for "inline" placement (in the flow).
 */
function computeLayout(trigger, panel, placement) {
  if (placement === "inline" || window.matchMedia(PHONE).matches) return null;
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const w = panel.offsetWidth;
  const h = panel.scrollHeight + 2; // natural height (borders), even while a max-height applies
  if (h > vh - 2 * MARGIN || w > vw - 2 * MARGIN) return { mode: "centered" };

  const r = trigger.getBoundingClientRect();
  // "side" opens beside the whole sidebar, not beside the button inside it.
  const sideRight = placement === "side" ? (trigger.closest("aside")?.getBoundingClientRect().right ?? r.right) : r.right;
  const clampX = (x) => Math.min(Math.max(x, MARGIN), vw - MARGIN - w);
  const clampY = (y) => Math.min(Math.max(y, MARGIN), vh - MARGIN - h);
  const candidates = {
    below: () => (r.bottom + GAP + h <= vh - MARGIN ? { top: r.bottom + GAP, left: clampX(r.left) } : null),
    above: () => (r.top - GAP - h >= MARGIN ? { top: r.top - GAP - h, left: clampX(r.left) } : null),
    right: () =>
      sideRight + GAP + w <= vw - MARGIN
        ? { left: sideRight + GAP, top: clampY(placement === "side" ? r.bottom - h : r.top) }
        : null,
    left: () => (r.left - GAP - w >= MARGIN ? { left: r.left - GAP - w, top: clampY(r.top) } : null),
  };
  const order = placement === "side" ? ["right", "above", "below", "left"] : ["below", "above", "right", "left"];
  for (const side of order) {
    const spot = candidates[side]();
    if (spot) return { mode: "anchored", side, top: Math.round(spot.top), left: Math.round(spot.left) };
  }
  return { mode: "centered" };
}

function sameLayout(a, b) {
  return a === b || (a && b && a.mode === b.mode && a.top === b.top && a.left === b.left && a.side === b.side);
}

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
 */
export default function Popover({
  title,
  triggerContent,
  triggerClassName = "",
  triggerLabel,
  placement = "below",
  className = "",
  mountOnOpen = false,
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
    let frame = 0;
    function onMove() {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(place);
    }
    document.addEventListener("keydown", onKey, true);
    document.addEventListener("pointerdown", onPointer);
    window.addEventListener("resize", onMove);
    window.addEventListener("scroll", onMove, true);
    return () => {
      cancelAnimationFrame(frame);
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

  const centered = layout?.mode === "centered";
  const style = !layout
    ? undefined
    : centered
      ? { top: "50%", left: "50%", right: "auto", bottom: "auto", maxHeight: `calc(100vh - ${2 * MARGIN}px)` }
      : { top: layout.top, left: layout.left, right: "auto", bottom: "auto" };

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
      >
        <button type="button" className="popover-close" onClick={close} aria-label="Close">
          <Icon name="close" />
        </button>
        <h2 id={titleId} className="popover-title" tabIndex={-1} ref={headingRef}>
          {title}
        </h2>
        <div className="popover-body">{(!mountOnOpen || open) && children}</div>
      </div>
    </div>
  );
}
