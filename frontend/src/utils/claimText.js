// Display helpers for /ask `claim_support` (feat/claim-support). Nothing here judges a claim: the labels
// come from the backend (claim_support.py, word matching against the passages the answer used).

/** Plain words per label: `word` heads the popover, `legend` is the legend line, `sr` follows the marker
 * for screen readers. "weak" mostly means the passage says it in other words (the thresholds are strict),
 * so it is worded as a match, not a doubt. */
export const CLAIM_LABELS = {
  supported: {
    word: "Closely matches a judgment passage",
    legend: "closely matches a passage",
    sr: "closely matches a judgment passage",
  },
  weak: {
    word: "Similar passage found (different wording)",
    legend: "similar passage, different wording",
    sr: "a similar judgment passage was found, in different wording",
  },
  unsupported: {
    word: "No matching passage found in the judgments used",
    legend: "no matching passage found",
    sr: "no matching passage found in the judgments used",
  },
  "no-source": { word: "General statement, no source", legend: "general statement", sr: "general statement, no source" },
};

export const CLAIM_ORDER = ["supported", "weak", "unsupported", "no-source"];

/** What one cited judgment's passage does for a statement (popover, when a statement cites several). */
export const LINK_WORDS = {
  supported: "closely matches",
  weak: "similar, different wording",
  unsupported: "no matching passage",
};

export const CLAIM_REASONS = {
  reported_from_other_case: (name) =>
    `This passage reports it as the ruling in ${name}, not as this judgment's own.`,
  cited_case_not_in_sources: () => "It cites a case that was not among the judgments used.",
  uncited_passage: () => "The answer doesn't cite a case here; this passage uses the same words.",
  partial_overlap: () => "The passage says something similar, in different words or only in part.",
  no_overlap: () => "Few of its words appear in any passage the answer was built from.",
};

/** The claims to show for a response, or [] (declined answers, old saved responses, a failed check). */
export function visibleClaims(response) {
  const claims = response?.claim_support?.claims;
  if (!Array.isArray(claims) || response?.answer_kind === "declined") return [];
  return claims.filter((c) => c && CLAIM_LABELS[c.label] && typeof c.text === "string" && c.text);
}

function plural(n, word) {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

/** "4 of 5 statements match a judgment passage (1 closely) · 1 not found · 1 general statement": supported
 * and weak both count as a match; parts with nothing to report are left out; "" when nothing was checked. */
export function claimSummaryText(summary) {
  const checked = Number(summary?.checked) || 0;
  const general = Number(summary?.no_source) || 0;
  if (!checked && !general) return "";
  const closely = Number(summary?.supported) || 0;
  const match = closely + (Number(summary?.weak) || 0);
  const notFound = Number(summary?.unsupported) || 0;
  const parts = [];
  if (checked) {
    parts.push(`${match} of ${plural(checked, "statement")} ${checked === 1 ? "matches" : "match"} a judgment passage (${closely} closely)`);
  }
  if (notFound) parts.push(`${notFound} not found`);
  if (general) parts.push(plural(general, "general statement"));
  return parts.join(" · ");
}

/** Where each claim sits in `segment` (a part of the answer as rendered): claims are verbatim lines of
 * the answer, found in order; a claim not in this segment is skipped. */
export function locateClaims(segment, claims) {
  const text = String(segment || "");
  const found = [];
  let cursor = 0;
  (claims || []).forEach((claim) => {
    const start = text.indexOf(claim.text, cursor);
    if (start < 0) return;
    found.push({ claim, start, end: start + claim.text.length });
    cursor = start + claim.text.length;
  });
  return found;
}

const PHRASING_PARENTS = new Set(["paragraph", "heading", "tableCell"]);

function span(node) {
  const start = node?.position?.start?.offset;
  const end = node?.position?.end?.offset;
  return Number.isInteger(start) && Number.isInteger(end) ? [start, end] : null;
}

/** The deepest paragraph-like node whose source range holds offset `at`. */
function containerAt(node, at) {
  if (PHRASING_PARENTS.has(node.type)) return node;
  for (const child of node.children || []) {
    const range = span(child);
    if (range && range[0] <= at && at < range[1] && Array.isArray(child.children)) {
      const inner = containerAt(child, at);
      if (inner) return inner;
    }
  }
  return null;
}

function sliceText(node, from, to) {
  const [start] = span(node);
  return {
    ...node,
    value: node.value.slice(from - start, to - start),
    position: { start: { offset: from }, end: { offset: to } },
  };
}

/** Wraps the children of `parent` that fall in [start, end) in a claim node and puts the marker after it.
 * A text node cut by the range is split (when its value matches its source length); any other node the
 * range touches is taken whole. */
function wrap(parent, start, end, index) {
  const before = [];
  const inside = [];
  const after = [];
  for (const child of parent.children) {
    const range = span(child);
    if (!range) {
      // A node without a source position stays next to its neighbours.
      if (after.length) after.push(child);
      else if (inside.length) inside.push(child);
      else before.push(child);
      continue;
    }
    const [s, e] = range;
    if (e <= start) before.push(child);
    else if (s >= end) after.push(child);
    else if (child.type === "text" && child.value.length === e - s) {
      if (s < start) before.push(sliceText(child, s, start));
      inside.push(sliceText(child, Math.max(s, start), Math.min(e, end)));
      if (e > end) after.push(sliceText(child, end, e));
    } else {
      inside.push(child);
    }
  }
  if (!inside.length) return false;
  const props = { dataClaim: String(index) };
  parent.children = [
    ...before,
    { type: "claimSpan", data: { hName: "u", hProperties: props }, children: inside },
    { type: "claimMark", data: { hName: "small", hProperties: props }, children: [] },
    ...after,
  ];
  return true;
}

/**
 * A remark plugin for one rendered `segment` of the answer: each claim found in it is wrapped in
 * <u data-claim="i"> (styled only when it needs attention) followed by <small data-claim="i"> (the
 * marker). `i` is the claim's index in `claims`. Runs before remarkCitations, which needs no positions.
 */
export function remarkClaims(segment, claims) {
  const located = locateClaims(segment, claims);
  const indexOf = new Map((claims || []).map((c, i) => [c, i]));
  return function plugin() {
    return (tree) => {
      // Last first, so wrapping one claim never shifts the nodes of another in the same paragraph.
      [...located].reverse().forEach(({ claim, start, end }) => {
        const parent = containerAt(tree, start);
        if (!parent) return;
        const [, parentEnd] = span(parent) || [0, end];
        wrap(parent, start, Math.min(end, parentEnd), indexOf.get(claim));
      });
    };
  };
}
