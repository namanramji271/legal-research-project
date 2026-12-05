// Judgment reader helpers (feat/judgment-reader P3): the hash deep link, labels, the copied
// citation, the header for each role, search within, and splitting a paragraph into marked runs.
// Pure functions, tested by node --test (reader.test.js).

import { shortCaseTitle } from "./caseName.js";

export {
  CASE_NAME_MAX_CHARS, EXCERPT_MAX_CHARS, docIdOfChunk, parseReaderHash, readerHash, readerLinkFor, readerQuery,
} from "./readerLink.js";

/** The label printed beside a block: "para 12", "paras 8–9", "part 3", with "opinion 2, " in
 * judgments with separate opinions. Blank for the opening block and the next report's text. */
export function blockLabel(paragraph, opinions = 1) {
  if (!paragraph || !paragraph.label) return "";
  if (opinions > 1 && paragraph.opinion > 1 && paragraph.kind === "court") {
    return `opinion ${paragraph.opinion}, ${paragraph.label}`;
  }
  return paragraph.label;
}

/** The citation copied for a block. Public: the pinpoint alone (an SCR citation has no party
 * names); other roles: "Abid v. State of U. P., [1990] 1 S.C.R. 12, para 3". Null when the block
 * has no pinpoint (the next report's text). */
export function copiedCitation(judgment, paragraph, role) {
  const pinpoint = paragraph ? paragraph.pinpoint : judgment?.citation;
  if (!pinpoint) return null;
  if (role === "public") return pinpoint;
  const title = shortCaseTitle(judgment?.case_name || "");
  return title ? `${title}, ${pinpoint}` : pinpoint;
}

// A block's page is shown (and goes into its pinpoint, backend judgment_reader.pinpoint) only when
// it spans at most this many pages; a wider range means the page headers are missing there.
export const PAGE_MAX_SPAN = 2;

/** "p. 571" or "pp. 571–572" beside a block; "" when its page is unknown or only a wide range. */
export function pageLabel(paragraph) {
  const from = paragraph?.page_from;
  if (!from) return "";
  const to = paragraph.page_to || from;
  if (to === from) return `p. ${from}`;
  return to - from + 1 <= PAGE_MAX_SPAN ? `pp. ${from}–${to}` : "";
}

/** What the header shows. Public: no party names, with a note that the names are in the text. */
export function readerHeader(judgment, role) {
  const year = judgment?.year || null;
  const citation = judgment?.citation || "";
  if (role === "public") {
    return {
      title: year ? `A Supreme Court judgment, decided ${year}` : "A Supreme Court judgment",
      citation,
      note: "Party names are left out here. They appear in the judgment text below.",
      tabTitle: "Judgment",
    };
  }
  const title = shortCaseTitle(judgment?.case_name || "") || "Judgment";
  return { title, citation, note: null, tabTitle: title };
}

/** Lower case, every whitespace character a plain space, same length as the text (so match
 * offsets are offsets in the text): a character whose lower case is longer is kept as written. */
function foldForSearch(text) {
  const value = String(text || "");
  const lower = value.toLowerCase();
  const folded = lower.length === value.length ? lower
    : value.replace(/[\s\S]/g, (ch) => (ch.toLowerCase().length === 1 ? ch.toLowerCase() : ch));
  return folded.replace(/\s/g, " ");
}

/** Every case-insensitive match of `query` in the blocks, in reading order: [{key, from, to}]. */
export function findMatches(paragraphs, query, limit = 2000) {
  const needle = String(query || "").trim().replace(/\s+/g, " ").toLowerCase();
  if (needle.length < 2) return [];
  const matches = [];
  for (const p of paragraphs || []) {
    const hay = foldForSearch(p.text);
    let at = hay.indexOf(needle);
    while (at !== -1) {
      matches.push({ key: p.key, from: at, to: at + needle.length });
      if (matches.length >= limit) return matches;
      at = hay.indexOf(needle, at + needle.length);
    }
  }
  return matches;
}

/** The next (step 1) or previous (step -1) match index, wrapping round. -1 when there are none. */
export function stepMatch(current, count, step) {
  if (count <= 0) return -1;
  if (current < 0) return step < 0 ? count - 1 : 0;
  return (((current + step) % count) + count) % count;
}

/** A code-point offset (Python's str index, as the API sends) as a UTF-16 index (JavaScript's). */
export function toUtf16Index(text, codePoint) {
  if (!/[\uD800-\uDFFF]/.test(text)) return codePoint;
  let index = 0;
  for (let cp = 0; cp < codePoint && index < text.length; cp += 1) {
    index += text.codePointAt(index) > 0xffff ? 2 : 1;
  }
  return index;
}

/**
 * The runs of a block's text for rendering: [{text, highlight, match, current}]. `highlight` is
 * the API's range for this block ({from, to} in code points) or null; `matches` are search-within
 * matches in this block ({from, to, index} in UTF-16), `currentIndex` the selected one.
 */
export function segmentText(text, highlight, matches = [], currentIndex = -1) {
  const value = String(text || "");
  const cuts = new Set([0, value.length]);
  let hl = null;
  if (highlight) {
    hl = [toUtf16Index(value, highlight.from), toUtf16Index(value, highlight.to)].map((n) => Math.max(0, Math.min(n, value.length)));
    cuts.add(hl[0]).add(hl[1]);
  }
  for (const m of matches) cuts.add(m.from).add(m.to);
  const points = [...cuts].filter((n) => n >= 0 && n <= value.length).sort((a, b) => a - b);
  const runs = [];
  for (let i = 0; i < points.length - 1; i += 1) {
    const [from, to] = [points[i], points[i + 1]];
    if (from === to) continue;
    const match = matches.find((m) => m.from <= from && to <= m.to);
    const run = {
      text: value.slice(from, to),
      highlight: Boolean(hl && hl[0] <= from && to <= hl[1]),
      match: match ? match.index : null,
      current: Boolean(match && match.index === currentIndex),
    };
    const last = runs[runs.length - 1];
    if (last && last.highlight === run.highlight && last.match === run.match && last.current === run.current) {
      last.text += run.text;
    } else {
      runs.push(run);
    }
  }
  return runs;
}

/** The words above the judgment about the passage that was followed into it. */
export function highlightNotice(highlight, paragraphs, opinions = 1) {
  if (!highlight) return null;
  if (!highlight.found) {
    return { level: "notice", word: "Passage not found.", text: "The exact passage could not be found in this text, so the whole judgment is shown." };
  }
  if (highlight.only_other_report) {
    return {
      level: "caution",
      word: "This passage is not from this judgment.",
      text: "It is in text from the next case in the law report, printed after this judgment in the source.",
    };
  }
  const byKey = new Map((paragraphs || []).map((p) => [p.key, p]));
  const labels = [...new Set(highlight.ranges.map((r) => blockLabel(byKey.get(r.key), opinions)).filter(Boolean))];
  const where = labels.length === 0 ? "the opening of the judgment"
    : labels.length === 1 ? labels[0] : `${labels[0]} to ${labels[labels.length - 1]}`;
  const tail = highlight.in_other_report ? " Part of it runs into text from the next case in the law report." : "";
  return { level: "notice", word: "Passage marked.", text: `The passage you followed is in ${where}.${tail}` };
}

// --- export (feat/judgment-reader P5): GET /judgments/export --------------------------------------

export const EXPORT_FORMATS = ["docx", "txt"];
export const EXPORT_MAX_KEYS = 300; // backend judgment_export.MAX_EXPORT_KEYS
const EXPORT_DOC_ID = /^[A-Za-z0-9_]{1,64}$/;
const EXPORT_KEY = /^[a-z0-9-]{1,20}$/;
const NOT_EXPORTED = "other-report"; // text from the next case in the law report

/** The blocks that can be chosen for download: every block but the next report's text. */
export function isExportable(paragraph) {
  return Boolean(paragraph) && paragraph.kind !== "other_report" && paragraph.key !== NOT_EXPORTED;
}

/**
 * The export request path: the whole judgment (no keys) or the chosen blocks (an array of block
 * keys, sent in the order given; the server puts them in the judgment's order). Null when there is
 * nothing valid to ask for: a bad doc id or format, an empty or oversized choice, the next
 * report's text, or a key twice.
 */
export function exportQuery({ docId, format = "docx", keys = null }) {
  if (!EXPORT_DOC_ID.test(String(docId || "")) || !EXPORT_FORMATS.includes(format)) return null;
  const params = new URLSearchParams({ doc_id: docId, format });
  if (keys !== null && keys !== undefined) {
    const list = [...keys].map((k) => String(k));
    if (list.length === 0 || list.length > EXPORT_MAX_KEYS) return null;
    if (new Set(list).size !== list.length) return null;
    if (list.some((k) => k === NOT_EXPORTED || !EXPORT_KEY.test(k))) return null;
    params.set("keys", list.join(","));
  }
  return `/judgments/export?${params.toString()}`;
}

/** The downloaded file's name, as the server's Content-Disposition gives it (which fetch cannot
 * read across origins): "1983_2_690_698.docx", "1983_2_690_698_selected.txt". */
export function exportFileName(docId, format, selected = false) {
  const safe = String(docId || "").replace(/[^A-Za-z0-9_]/g, "") || "judgment";
  const ext = EXPORT_FORMATS.includes(format) ? format : "docx";
  return `${safe}${selected ? "_selected" : ""}.${ext}`;
}
