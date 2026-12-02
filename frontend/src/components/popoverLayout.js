// Where a floating panel goes (Popover.jsx and the Ask citation preview).

export const MARGIN = 12; // never closer than this to the window edge
const GAP = 8; // between the trigger and the panel
const PHONE = "(max-width: 639px)";

/**
 * Where the panel goes on a tablet or desktop: anchored where it fits whole (in `placement` order),
 * clamped inside the window; if it fits nowhere anchored, centred in the window with its own scroll.
 * Returns null for a phone (the CSS bottom sheet) and for "inline" placement (in the flow).
 */
export function computeLayout(trigger, panel, placement) {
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

export function sameLayout(a, b) {
  return a === b || (a && b && a.mode === b.mode && a.top === b.top && a.left === b.left && a.side === b.side);
}
