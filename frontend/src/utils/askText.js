// Display-only helpers for Ask answers (shape-plan 4.2, 4.6.3). Nothing here re-checks a citation:
// the marks come from /ask `citation_mentions`, the checker's own outcome.

/**
 * The student persona's answer ends with a "Why this matters:" section (qa.py PERSONA_INSTRUCTIONS).
 * Returns { main, why } with the heading line removed from `why`; why is "" when there is none.
 */
export function splitWhyThisMatters(text) {
  const value = String(text || "");
  const match = /(^|\n)[ \t]*(?:#{1,6}[ \t]*)?(?:\*\*|__)?Why this matters:?(?:\*\*|__)?:?[ \t]*/i.exec(value);
  if (!match) return { main: value, why: "" };
  const main = value.slice(0, match.index).trimEnd();
  const why = value.slice(match.index + match[0].length).trim();
  return main ? { main, why } : { main: value, why: "" };
}

const HEADING = /^\s*(?:#{1,6}\s|\*\*[^*]+\*\*\s*:?\s*$)/;

/**
 * "Show full answer" (preview D Q4): a long answer shows its first blocks; the cut never leaves a
 * heading with nothing under it. Returns { head, tail } (tail "" when nothing is held back).
 */
export function splitAnswerBlocks(text, { keep = 4, minBlocks = 6, minChars = 900 } = {}) {
  const value = String(text || "").trim();
  // Blocks end at a blank line; a heading is a block of its own (answers often run "### 1. ..."
  // straight into its list).
  const blocks = [];
  let current = [];
  const close = () => {
    if (current.some((line) => line.trim())) blocks.push(current.join("\n"));
    current = [];
  };
  value.split("\n").forEach((line) => {
    if (!line.trim()) {
      close();
    } else if (HEADING.test(line)) {
      close();
      current.push(line);
      close();
    } else {
      current.push(line);
    }
  });
  close();
  if (blocks.length < minBlocks || value.length < minChars) return { head: value, tail: "" };
  let n = keep;
  while (n > 1 && HEADING.test(blocks[n - 1])) n -= 1;
  return { head: blocks.slice(0, n).join("\n\n"), tail: blocks.slice(n).join("\n\n") };
}

const escapeRegExp = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/**
 * A remark plugin that wraps each citation `mark` found in the answer's text (and inline code, the
 * way answers often quote case names) in a <cite data-mention="i"> element. Text split across
 * formatting is left unmarked; the trust line and the lists above still report every citation.
 */
export function remarkCitations(mentions) {
  const list = Array.isArray(mentions) ? mentions : [];
  // A case cited by its full corpus name ("ABID versus STATE OF U. P. [1990] 1 S.C.R. 12") is one
  // mark, not its party name and citation separately; the longest mark wins.
  const fullNames = list
    .map((m, index) => ({ mark: m?.status === "source" ? String(m.case_name || "").trim() : "", index }))
    .filter((m) => m.mark);
  const marks = [...fullNames, ...list.map((m, index) => ({ mark: String(m?.mark || m?.text || "").trim(), index }))]
    .filter((m) => m.mark.length >= 3)
    .sort((a, b) => b.mark.length - a.mark.length);
  const indexOf = new Map();
  marks.forEach((m) => {
    if (!indexOf.has(m.mark)) indexOf.set(m.mark, m.index);
  });
  const pattern = marks.length ? new RegExp(marks.map((m) => escapeRegExp(m.mark)).join("|"), "g") : null;

  function split(node) {
    const out = [];
    let last = 0;
    pattern.lastIndex = 0;
    for (let found = pattern.exec(node.value); found; found = pattern.exec(node.value)) {
      if (found.index > last) out.push({ ...node, value: node.value.slice(last, found.index) });
      out.push({
        type: "citeRef",
        data: { hName: "cite", hProperties: { dataMention: String(indexOf.get(found[0])) } },
        children: [{ type: "text", value: found[0] }],
      });
      last = found.index + found[0].length;
    }
    if (out.length === 0) return [node];
    if (last < node.value.length) out.push({ ...node, value: node.value.slice(last) });
    return out;
  }

  function walk(parent) {
    if (!Array.isArray(parent.children)) return;
    parent.children = parent.children.flatMap((child) => {
      if (child.type === "text" || child.type === "inlineCode") return split(child);
      if (child.type !== "link" && child.type !== "citeRef") walk(child);
      return [child];
    });
  }

  return function plugin() {
    return (tree) => {
      if (pattern) walk(tree);
    };
  };
}

/** 1-based footnote numbers for unverified mentions, by index in citation_mentions. */
export function unverifiedNumbers(mentions) {
  const numbers = new Map();
  (Array.isArray(mentions) ? mentions : []).forEach((m, i) => {
    if (m?.status === "unverified") numbers.set(i, numbers.size + 1);
  });
  return numbers;
}
