// Cites / cited by in the judgment reader (feat/precedent-links): the request path, the words for
// each entry and list, and the reader links. Pure functions, tested by node --test
// (precedentLinks.test.js). The API is GET /judgments/{doc_id}/links (backend/precedent_links.py).

import { shortCaseTitle } from "./caseName.js";
import { readerHash } from "./readerLink.js";

const DOC_ID = /^[A-Za-z0-9_]{1,64}$/;

export const EMPTY_CITES = "This judgment doesn't cite any other judgment in our collection.";
export const EMPTY_CITED_BY = "No judgment in our collection cites this one.";
export const EMPTY_OUTSIDE = "No citations to other law reports were found in the court's text.";
export const SOURCE_NOTE =
  "Found from law-report citations in the court's own words (not the headnote). Judgments in our collection are matched by their Supreme Court Reports citation; AIR, SCC and Cri LJ citations are listed but not linked. A case named without a citation is not matched.";

/** The request path, or null for something that is not a doc_id. */
export function linksQuery(docId) {
  return DOC_ID.test(String(docId || "")) ? `/judgments/${docId}/links` : null;
}

/**
 * The name shown for a judgment in a list. Public: no party names, as in the reader's heading
 * ("A Supreme Court judgment, decided 1976"); others: the short title ("Kishore v. State").
 */
export function entryTitle(entry, role) {
  const year = entry?.year || null;
  if (role === "public" || !entry?.title) {
    return year ? `A Supreme Court judgment, decided ${year}` : "A Supreme Court judgment";
  }
  return shortCaseTitle(entry.title) || entry.title;
}

/** "1 judgment" / "3 judgments", "1 citation" / "2 citations". */
export function countText(n, singular, plural = `${singular}s`) {
  const count = Number(n) || 0;
  return `${count} ${count === 1 ? singular : plural}`;
}

/** Link to a judgment in the reader, at a block when given. */
export function judgmentHref(docId, key = null) {
  return DOC_ID.test(String(docId || "")) ? readerHash({ docId, key }) : null;
}

/** "para 2, para 3": where a citation appears, for screen readers and the copied list. */
export function placesText(paragraphs) {
  return (paragraphs || []).map((p) => p.label || "the opening").join(", ");
}

/** The counts shown on the two list headings, from the API's counts (missing = 0). */
export function panelCounts(data) {
  const counts = data?.counts || {};
  const cites = Number(counts.cites_in_corpus) || 0;
  const outside = Number(counts.cites_outside) || 0;
  const citedBy = Number(counts.cited_by) || 0;
  return { cites, outside, citedBy, any: cites + outside + citedBy > 0 };
}

/** The collapsed panel's one-line summary: "Cites 2 in our collection · Cited by 1". */
export function panelSummary(data) {
  const { cites, citedBy } = panelCounts(data);
  return `Cites ${cites} in our collection · Cited by ${citedBy}`;
}
