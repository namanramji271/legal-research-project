/**
 * Section references (DESIGN.md "Chips, badges and plates"; shape-plan 2.2). IPC is ochre and
 * outlined, BNS petrol and filled, and the code word is always printed: never colour alone.
 * Shared by the landing page now and the app pages in Phase 3.
 */
export function SectionChip({ code, number, className = "" }) {
  const kind = code === "BNS" ? "bns" : "ipc";
  return (
    <span className={`sec-chip sec-chip-${kind}${className ? ` ${className}` : ""}`}>
      <span className="sec-chip-code">{code}</span>
      <span className="sec-chip-num">{number}</span>
    </span>
  );
}

/** "IPC 302 → BNS 103(1)" (or the reverse when `from` is BNS), with an optional "changed" flag. */
export function MappingBadge({ ipc, bns, from = "IPC", changed = false }) {
  const first = from === "BNS" ? ["BNS", bns] : ["IPC", ipc];
  const second = from === "BNS" ? ["IPC", ipc] : ["BNS", bns];
  return (
    <span className="sec-badge">
      <SectionChip code={first[0]} number={first[1]} />
      <span className="sec-badge-arrow" aria-hidden="true">→</span>
      <SectionChip code={second[0]} number={second[1]} />
      {changed && <span className="sec-badge-flag">changed</span>}
    </span>
  );
}
