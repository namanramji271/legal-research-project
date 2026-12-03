/** True when the visitor asked for reduced motion: every interaction then shows its end state. */
export function prefersReducedMotion() {
  return typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}
