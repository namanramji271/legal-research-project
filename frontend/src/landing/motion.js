/** True when the visitor asked for reduced motion: every interaction then shows its end state. */
export function prefersReducedMotion() {
  return typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

/** Title-case a v2 case title ("ABID versus STATE OF U. P.") and split off its SCR citation. */
export function splitCase(name) {
  const match = /^(.*?)\s*(\[\d{4}\].*)$/.exec(String(name));
  const title = match ? match[1] : String(name);
  const cite = match ? match[2] : "";
  const pretty = title
    .toLowerCase()
    .replace(/(^|[\s(.&@-])([a-z])/g, (m, a, b) => a + b.toUpperCase())
    .replace(/\bVersus\b/g, "v.");
  return { title: pretty, cite };
}
