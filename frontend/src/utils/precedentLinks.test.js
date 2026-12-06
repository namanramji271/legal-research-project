// node --test (npm test): cites / cited by helpers.
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  EMPTY_CITED_BY, EMPTY_CITES, countText, entryTitle, judgmentHref, linksQuery, panelCounts, panelSummary, placesText,
} from "./precedentLinks.js";

const KISHORE = { doc_id: "1976_3_651_660", citation: "[1976] 3 S.C.R. 651", title: "KISHORE versus STATE", year: 1976 };

test("request path only for a doc_id", () => {
  assert.equal(linksQuery("1976_3_651_660"), "/judgments/1976_3_651_660/links");
  assert.equal(linksQuery("S_2003_3_528_537"), "/judgments/S_2003_3_528_537/links");
  for (const bad of ["", null, "../x", "a/b", "x".repeat(65), "1976 3"]) assert.equal(linksQuery(bad), null);
});

test("entry title: short title, and no party names for public", () => {
  assert.equal(entryTitle(KISHORE, "lawyer"), "Kishore v. State");
  assert.equal(entryTitle(KISHORE, "public"), "A Supreme Court judgment, decided 1976");
  assert.equal(entryTitle({ ...KISHORE, year: null }, "public"), "A Supreme Court judgment");
  assert.equal(entryTitle({ ...KISHORE, title: "" }, "judge"), "A Supreme Court judgment, decided 1976");
});

test("links into the reader", () => {
  assert.equal(judgmentHref("1976_3_651_660"), "#/judgment/1976_3_651_660");
  assert.equal(judgmentHref("1976_3_651_660", "para-3"), "#/judgment/1976_3_651_660/para-3");
  assert.equal(judgmentHref("1976_3_651_660", "op2-para-1"), "#/judgment/1976_3_651_660/op2-para-1");
  assert.equal(judgmentHref("bad id"), null);
});

test("counts and words", () => {
  assert.equal(countText(1, "judgment"), "1 judgment");
  assert.equal(countText(0, "judgment"), "0 judgments");
  assert.equal(countText(3, "citation"), "3 citations");
  assert.equal(placesText([{ key: "para-2", label: "para 2" }, { key: "intro", label: "opening" }]), "para 2, opening");
  assert.equal(placesText([{ key: "intro", label: "" }]), "the opening");
  const data = { counts: { cites_in_corpus: 2, cites_outside: 5, cited_by: 0 } };
  assert.deepEqual(panelCounts(data), { cites: 2, outside: 5, citedBy: 0, any: true });
  assert.deepEqual(panelCounts(null), { cites: 0, outside: 0, citedBy: 0, any: false });
  assert.equal(panelSummary(data), "Cites 2 in our collection · Cited by 0");
});

test("plain-words empty states", () => {
  assert.equal(EMPTY_CITES, "This judgment doesn't cite any other judgment in our collection.");
  assert.equal(EMPTY_CITED_BY, "No judgment in our collection cites this one.");
});
