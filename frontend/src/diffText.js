/**
 * Helpers for the word diff from /mapping/detail (backend section_texts.word_diff). Ops, in reading
 * order:
 *   { op: "equal", text, old_text }   words both codes share; text is the BNS side's own punctuation,
 *                                     old_text the IPC side's
 *   { op: "removed" | "added", text } words only the IPC / only the BNS text has
 *   { op: "label", side: "old" | "new", text }  a clause label such as "(1)" at the start of one
 *                                     extract: a label, not a change in wording
 * Punctuation alone is never a change; the backend compares words without it.
 */

/** The text an op shows on one side ("ipc" or "bns"), or "" when the op is not on that side. */
export function opText(op, side) {
  if (op.op === "equal") return side === "ipc" ? (op.old_text ?? op.text) : op.text;
  if (op.op === "label") return (op.side === "old") === (side === "ipc") ? op.text : "";
  if (op.op === "removed") return side === "ipc" ? op.text : "";
  if (op.op === "added") return side === "bns" ? op.text : "";
  return "";
}

/** True when the ops hold no word change (punctuation and clause labels aside). */
export function sameWording(ops) {
  return Array.isArray(ops) && !ops.some((op) => op.op === "removed" || op.op === "added");
}

/**
 * Changes for Previous / Next: each run of removed and/or added ops (a deletion next to its
 * replacement is one change). Returns [{ index, ops: [opIndex, ...] }].
 */
export function changeGroups(ops) {
  const groups = [];
  let current = null;
  (ops || []).forEach((op, i) => {
    if (op.op === "removed" || op.op === "added") {
      if (!current) {
        current = { index: groups.length, ops: [] };
        groups.push(current);
      }
      current.ops.push(i);
    } else {
      current = null;
    }
  });
  return groups;
}
