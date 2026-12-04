// node --test (npm test): claim display helpers. mdast-util-from-markdown is the parser react-markdown uses.
import assert from "node:assert/strict";
import { test } from "node:test";
import { fromMarkdown } from "mdast-util-from-markdown";
import { CLAIM_LABELS, LINK_WORDS, claimSummaryText, locateClaims, remarkClaims, visibleClaims } from "./claimText.js";

const MITHU = "MITHU, ETC., ETC. versus STATE OF PUNJAB ETC. ETC. [1983] 2 S.C.R. 690";
const ANSWER = [
  "### Punishment",
  `* **Normal Sentence vs. Exceptional:** Life imprisonment is the normal sentence (Case: \`${MITHU}\`).`,
  "* Courts impose death only in the rarest of rare cases. Special reasons must be stated.",
].join("\n");
const CLAIMS = [
  { text: `**Normal Sentence vs. Exceptional:** Life imprisonment is the normal sentence (Case: \`${MITHU}\`).`, label: "supported" },
  { text: "Courts impose death only in the rarest of rare cases.", label: "unsupported" },
  { text: "Special reasons must be stated.", label: "weak" },
];

function run(segment, claims) {
  const tree = fromMarkdown(segment);
  remarkClaims(segment, claims)()(tree);
  return tree;
}

function collect(node, type, out = []) {
  if (node.type === type) out.push(node);
  (node.children || []).forEach((child) => collect(child, type, out));
  return out;
}

function plain(node) {
  if (node.type === "text" || node.type === "inlineCode") return node.value;
  return (node.children || []).map(plain).join("");
}

test("each claim is wrapped and followed by its marker, in its own list item", () => {
  const tree = run(ANSWER, CLAIMS);
  const spans = collect(tree, "claimSpan");
  const marks = collect(tree, "claimMark");
  assert.equal(spans.length, 3);
  assert.equal(marks.length, 3);
  assert.deepEqual(spans.map((s) => s.data.hProperties.dataClaim), ["0", "1", "2"]);
  assert.equal(plain(spans[1]), "Courts impose death only in the rarest of rare cases.");
  assert.equal(plain(spans[2]), "Special reasons must be stated.");
  // The bold label and the code-span citation stay inside the first claim.
  assert.ok(plain(spans[0]).startsWith("Normal Sentence vs. Exceptional:"));
  assert.ok(plain(spans[0]).includes(MITHU));
  // The heading is untouched.
  assert.equal(plain(collect(tree, "heading")[0]), "Punishment");
});

test("text outside the claims is kept", () => {
  const segment = "Intro line without a claim.\n\nCourts impose death only in the rarest of rare cases.";
  const tree = run(segment, [CLAIMS[1]]);
  assert.equal(plain(tree).replace(/\s+/g, " "), "Intro line without a claim.Courts impose death only in the rarest of rare cases.");
  assert.equal(collect(tree, "claimSpan").length, 1);
});

test("claims not in the segment are skipped; order is kept", () => {
  assert.deepEqual(locateClaims("Special reasons must be stated.", CLAIMS).map((f) => f.claim.label), ["weak"]);
  assert.equal(collect(run("Nothing here.", CLAIMS), "claimMark").length, 0);
});

test("summary text and visibility", () => {
  assert.equal(claimSummaryText({ supported: 1, weak: 3, unsupported: 1, no_source: 1, checked: 5 }),
    "4 of 5 statements match a judgment passage (1 closely) · 1 not found · 1 general statement");
  assert.equal(claimSummaryText({ supported: 1, weak: 0, unsupported: 0, checked: 1, no_source: 0 }),
    "1 of 1 statement matches a judgment passage (1 closely)");
  assert.equal(claimSummaryText({ supported: 0, weak: 0, unsupported: 2, checked: 2, no_source: 2 }),
    "0 of 2 statements match a judgment passage (0 closely) · 2 not found · 2 general statements");
  assert.equal(claimSummaryText({ checked: 0, no_source: 0 }), "");
  const response = { answer_kind: "answer", claim_support: { claims: CLAIMS } };
  assert.equal(visibleClaims(response).length, 3);
  assert.deepEqual(visibleClaims({ ...response, answer_kind: "declined" }), []);
  assert.deepEqual(visibleClaims({ claim_support: null }), []);
  assert.deepEqual(visibleClaims({}), []);
});

test("plain words: weak reads as a match in other words, nothing says entailment", () => {
  assert.equal(CLAIM_LABELS.supported.word, "Closely matches a judgment passage");
  assert.equal(CLAIM_LABELS.weak.word, "Similar passage found (different wording)");
  assert.equal(CLAIM_LABELS.unsupported.word, "No matching passage found in the judgments used");
  const all = JSON.stringify([CLAIM_LABELS, LINK_WORDS]).toLowerCase();
  assert.ok(!/entail|backed/.test(all));
});
