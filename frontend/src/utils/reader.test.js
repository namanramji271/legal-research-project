// node --test (npm test): judgment reader helpers.
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  CASE_NAME_MAX_CHARS, EXCERPT_MAX_CHARS, PAGE_MAX_SPAN, docIdOfChunk, readerLinkFor, blockLabel, copiedCitation, pageLabel, findMatches, highlightNotice, parseReaderHash, readerHash,
  readerHeader, readerQuery, segmentText, stepMatch, toUtf16Index, EXPORT_MAX_KEYS, exportFileName, exportQuery, isExportable,
} from "./reader.js";

const ABID = {
  case_name: "ABID versus STATE OF U. P. [1990] 1 S.C.R. 12", citation: "[1990] 1 S.C.R. 12", year: 1990,
};
const PARA_3 = { key: "para-3", kind: "court", n: 3, n_to: 3, opinion: 1, label: "para 3", pinpoint: "[1990] 1 S.C.R. 12, para 3" };

test("hash: the plain deep link", () => {
  assert.deepEqual(parseReaderHash("#/judgment/2015_7_268_290/para-12"),
    { docId: "2015_7_268_290", caseName: null, key: "para-12", chunkId: null, excerpt: null });
  assert.deepEqual(parseReaderHash("#/judgment/S_2003_3_528_537"),
    { docId: "S_2003_3_528_537", caseName: null, key: null, chunkId: null, excerpt: null });
});

test("hash: every block key form, and unknown keys dropped", () => {
  for (const key of ["para-1", "op2-para-3", "part-7", "intro", "op2-intro", "other-report"]) {
    assert.equal(parseReaderHash(`#/judgment/1990_1_12_20/${key}`).key, key);
  }
  for (const key of ["para-", "paragraph-3", "<script>", "part-x"]) {
    assert.equal(parseReaderHash(`#/judgment/1990_1_12_20/${encodeURIComponent(key)}`).key, null);
  }
});

test("hash: not a reader link, or a bad doc id", () => {
  for (const hash of ["", "#", "#search", "#/judgments/1990_1_12_20", "#/judgment/", "#/judgment/../x",
    "#/judgment/a%20b", "#/judgment/1990_1_12_20/para-3/extra", "#/judgment/%E0%A4%A"]) {
    assert.equal(parseReaderHash(hash), null, hash);
  }
});

test("hash: round trip with chunk and excerpt", () => {
  const target = { docId: "2001_3_409_423", caseName: null, key: "para-4", chunkId: "2001_3_409_423_c005",
    excerpt: "…the complaint & the cheque? 50% = ok #1…" };
  const hash = readerHash(target);
  assert.ok(hash.startsWith("#/judgment/2001_3_409_423/para-4?"));
  assert.deepEqual(parseReaderHash(hash), target);
  assert.equal(readerHash({ docId: "1990_1_12_20" }), "#/judgment/1990_1_12_20");
});

test("hash: excerpt capped at the API bound, bad chunk ids dropped", () => {
  const long = parseReaderHash(readerHash({ docId: "x_1", excerpt: "a".repeat(EXCERPT_MAX_CHARS + 50) }));
  assert.equal(long.excerpt.length, EXCERPT_MAX_CHARS);
  assert.equal(parseReaderHash("#/judgment/x_1?chunk=bad%20id").chunkId, null);
  assert.equal(parseReaderHash("#/judgment/x_1?excerpt=%20%20").excerpt, null);
});

test("read request path", () => {
  assert.equal(readerQuery({ docId: "1990_1_12_20" }), "/judgments/read?doc_id=1990_1_12_20");
  assert.equal(readerQuery({ docId: "1990_1_12_20", chunkId: "1990_1_12_20_c001", excerpt: "a b&c" }),
    "/judgments/read?doc_id=1990_1_12_20&chunk_id=1990_1_12_20_c001&excerpt=a+b%26c");
});

test("labels: paras, parts, opinions, blank blocks", () => {
  assert.equal(blockLabel(PARA_3), "para 3");
  assert.equal(blockLabel({ ...PARA_3, n_to: 4, label: "paras 3–4" }), "paras 3–4");
  assert.equal(blockLabel({ key: "part-2", kind: "part", opinion: 1, label: "part 2" }, 1), "part 2");
  assert.equal(blockLabel({ ...PARA_3, key: "op2-para-3", opinion: 2 }, 2), "opinion 2, para 3");
  assert.equal(blockLabel({ ...PARA_3, opinion: 1 }, 2), "para 3");
  assert.equal(blockLabel({ key: "intro", kind: "intro", label: "" }), "");
  assert.equal(blockLabel({ key: "other-report", kind: "other_report", label: "", opinion: 0 }), "");
});

test("copied citation: names for professionals, the pinpoint alone for public", () => {
  assert.equal(copiedCitation(ABID, PARA_3, "lawyer"), "Abid v. State of U. P., [1990] 1 S.C.R. 12, para 3");
  assert.equal(copiedCitation(ABID, PARA_3, "student"), "Abid v. State of U. P., [1990] 1 S.C.R. 12, para 3");
  assert.equal(copiedCitation(ABID, PARA_3, "public"), "[1990] 1 S.C.R. 12, para 3");
  assert.ok(!copiedCitation(ABID, PARA_3, "public").includes("Abid"));
  assert.equal(copiedCitation(ABID, { ...PARA_3, pinpoint: "[1990] 1 S.C.R. 12, paras 8–9" }, "judge"),
    "Abid v. State of U. P., [1990] 1 S.C.R. 12, paras 8–9");
  assert.equal(copiedCitation(ABID, { key: "other-report", pinpoint: null }, "lawyer"), null);
  assert.equal(copiedCitation(ABID, null, "public"), "[1990] 1 S.C.R. 12");
  assert.equal(copiedCitation(ABID, null, "lawyer"), "Abid v. State of U. P., [1990] 1 S.C.R. 12");
});

test("header: public has no party names", () => {
  const pub = readerHeader(ABID, "public");
  assert.equal(pub.title, "A Supreme Court judgment, decided 1990");
  assert.equal(pub.citation, "[1990] 1 S.C.R. 12");
  assert.match(pub.note, /appear in the judgment text/i);
  assert.ok(!JSON.stringify(pub).toUpperCase().includes("ABID"));
  assert.equal(readerHeader({ ...ABID, year: null }, "public").title, "A Supreme Court judgment");
  const lawyer = readerHeader(ABID, "lawyer");
  assert.deepEqual([lawyer.title, lawyer.note], ["Abid v. State of U. P.", null]);
});

const BLOCKS = [
  { key: "intro", text: "Private defence. PRIVATE defence" },
  { key: "para-1", text: "no match here" },
  { key: "para-2", text: "the right of private defence and private defence" },
];

test("search within: case-insensitive, in reading order, too-short queries ignored", () => {
  assert.deepEqual(findMatches(BLOCKS, "private defence"), [
    { key: "intro", from: 0, to: 15 }, { key: "intro", from: 17, to: 32 },
    { key: "para-2", from: 13, to: 28 }, { key: "para-2", from: 33, to: 48 }]); // a no-break space matches a space
  assert.deepEqual(findMatches(BLOCKS, "  PRIVATE   DEFENCE "), findMatches(BLOCKS, "private defence"));
  assert.deepEqual(findMatches(BLOCKS, "d"), []);
  assert.deepEqual(findMatches(BLOCKS, ""), []);
  assert.equal(findMatches(BLOCKS, "e", 3).length, 0);
  assert.equal(findMatches([{ key: "a", text: "aaaaaa" }], "aa").length, 3);
  // "İ" lowercases to two characters: offsets still point into the original text
  const turkish = "İstanbul private defence";
  const [hit] = findMatches([{ key: "a", text: turkish }], "private");
  assert.equal(turkish.slice(hit.from, hit.to), "private");
  assert.equal(findMatches([{ key: "a", text: "ab ".repeat(50) }], "ab", 10).length, 10);
});

test("search within: next and previous wrap round", () => {
  assert.equal(stepMatch(-1, 3, 1), 0);
  assert.equal(stepMatch(-1, 3, -1), 2);
  assert.equal(stepMatch(2, 3, 1), 0);
  assert.equal(stepMatch(0, 3, -1), 2);
  assert.equal(stepMatch(1, 3, 1), 2);
  assert.equal(stepMatch(0, 0, 1), -1);
});

test("segments: highlight and search marks split the text without losing any of it", () => {
  const text = "The right of private defence extends to causing death.";
  const runs = segmentText(text, { from: 13, to: 28 }, [{ from: 4, to: 9, index: 0 }, { from: 21, to: 28, index: 1 }], 1);
  assert.equal(runs.map((r) => r.text).join(""), text);
  assert.deepEqual(runs.map((r) => [r.text, r.highlight, r.match, r.current]), [
    ["The ", false, null, false],
    ["right", false, 0, false],
    [" of ", false, null, false],
    ["private ", true, null, false],
    ["defence", true, 1, true],
    [" extends to causing death.", false, null, false],
  ]);
  assert.deepEqual(segmentText("abc", null), [{ text: "abc", highlight: false, match: null, current: false }]);
  assert.deepEqual(segmentText("", null), []);
});

test("segments: highlight offsets are code points (Python) and clamp to the text", () => {
  const text = "a\u{1F600}bcd"; // one emoji: 2 UTF-16 units, 1 code point
  assert.equal(toUtf16Index(text, 2), 3);
  assert.equal(toUtf16Index("plain", 3), 3);
  const runs = segmentText(text, { from: 2, to: 99 });
  assert.deepEqual(runs.map((r) => [r.text, r.highlight]), [["a\u{1F600}", false], ["bcd", true]]);
});

const PARAS = [{ key: "intro", label: "" }, { key: "para-4", label: "para 4", opinion: 1, kind: "court" },
  { key: "para-5", label: "para 5", opinion: 1, kind: "court" }, { key: "other-report", label: "", kind: "other_report" }];

test("highlight notice: where the passage is, and the next report's text", () => {
  const one = highlightNotice({ found: true, ranges: [{ key: "para-4" }], in_other_report: false, only_other_report: false }, PARAS);
  assert.equal(one.text, "The passage you followed is in para 4.");
  const run = highlightNotice({ found: true, ranges: [{ key: "para-4" }, { key: "para-5" }, { key: "other-report" }],
    in_other_report: true, only_other_report: false }, PARAS);
  assert.equal(run.text, "The passage you followed is in para 4 to para 5. Part of it runs into text from the next case in the law report.");
  const only = highlightNotice({ found: true, ranges: [{ key: "other-report" }], in_other_report: true, only_other_report: true }, PARAS);
  assert.equal(only.level, "caution");
  assert.equal(only.word, "This passage is not from this judgment.");
  const opening = highlightNotice({ found: true, ranges: [{ key: "intro" }], in_other_report: false, only_other_report: false }, PARAS);
  assert.equal(opening.text, "The passage you followed is in the opening of the judgment.");
  assert.equal(highlightNotice({ found: false, reason: "text_not_found", ranges: [] }, PARAS).word, "Passage not found.");
  assert.equal(highlightNotice(null, PARAS), null);
});

test("page beside a block: exact or two pages, nothing for a wide range (the pinpoint rule)", () => {
  assert.equal(PAGE_MAX_SPAN, 2);
  assert.equal(pageLabel({ page_from: 571, page_to: 571 }), "p. 571");
  assert.equal(pageLabel({ page_from: 571, page_to: null }), "p. 571");
  assert.equal(pageLabel({ page_from: 571, page_to: 572 }), "pp. 571–572");
  assert.equal(pageLabel({ page_from: 571, page_to: 573 }), "");
  assert.equal(pageLabel({ page_from: 690, page_to: 698 }), "");
  assert.equal(pageLabel({ page_from: null, page_to: null }), "");
});

test("copied citation for a part with a wide page range is the citation alone", () => {
  const mithu = { case_name: "MITHU, ETC., ETC. versus STATE OF PUNJAB ETC. ETC. [1983] 2 S.C.R. 690", citation: "[1983] 2 S.C.R. 690" };
  const part = { key: "part-1", kind: "part", label: "part 1", page_from: 690, page_to: 698, pinpoint: "[1983] 2 S.C.R. 690" };
  assert.equal(copiedCitation(mithu, part, "lawyer"), "Mithu v. State of Punjab, [1983] 2 S.C.R. 690");
  assert.equal(copiedCitation(mithu, part, "public"), "[1983] 2 S.C.R. 690");
  assert.equal(pageLabel(part), "");
});

test("doc id of a chunk id", () => {
  assert.equal(docIdOfChunk("2001_3_409_423_c004"), "2001_3_409_423");
  assert.equal(docIdOfChunk("S_2003_3_528_537_c006"), "S_2003_3_528_537");
  assert.equal(docIdOfChunk("2022_16_743_854_c1030"), "2022_16_743_854");
  for (const bad of [null, "", "2001_3_409_423", "2001_3_409_423_c4", "a b_c001", "x_c001/../y"]) {
    assert.equal(docIdOfChunk(bad), null, String(bad));
  }
});

test("entry links: Search / Ask sources, claim popover, IPC <-> BNS, Compare", () => {
  // Search card and Ask source: doc id from the chunk, the chunk to highlight
  assert.equal(readerLinkFor({ chunkId: "2001_3_409_423_c004" }), "#/judgment/2001_3_409_423?chunk=2001_3_409_423_c004");
  // claim popover: the claim's excerpt too (searched inside the chunk by the API)
  const claim = readerLinkFor({ chunkId: "1983_2_690_713_c006", excerpt: "…the normal sentence is life imprisonment…" });
  assert.deepEqual(parseReaderHash(claim), { docId: "1983_2_690_713", caseName: null, key: null,
    chunkId: "1983_2_690_713_c006", excerpt: "…the normal sentence is life imprisonment…" });
  // IPC <-> BNS linked case: a doc id, no chunk
  assert.equal(readerLinkFor({ docId: "1983_2_690_713" }), "#/judgment/1983_2_690_713");
  // Compare: only a case name; the reader loads by name
  const byName = readerLinkFor({ caseName: "MITHU, ETC., ETC. versus STATE OF PUNJAB ETC. ETC. [1983] 2 S.C.R. 690" });
  assert.ok(byName.startsWith("#/judgment/by-name?case="));
  assert.deepEqual(parseReaderHash(byName), { docId: null, caseName: "MITHU, ETC., ETC. versus STATE OF PUNJAB ETC. ETC. [1983] 2 S.C.R. 690",
    key: null, chunkId: null, excerpt: null });
  assert.equal(readerQuery(parseReaderHash(byName)),
    "/judgments/read?case=MITHU%2C+ETC.%2C+ETC.+versus+STATE+OF+PUNJAB+ETC.+ETC.+%5B1983%5D+2+S.C.R.+690");
  // nothing to open
  assert.equal(readerLinkFor({}), null);
  assert.equal(readerLinkFor({ chunkId: "junk", caseName: " " }), null);
  // a chunk that is not this judgment's is not used for it
  assert.equal(readerLinkFor({ chunkId: "2001_3_409_423_c004", docId: "1983_2_690_713" }), "#/judgment/1983_2_690_713");
  assert.equal(parseReaderHash("#/judgment/1983_2_690_713?chunk=2001_3_409_423_c004").chunkId, null);
});

test("by-name links: empty or too long names are not reader links", () => {
  assert.equal(parseReaderHash("#/judgment/by-name"), null);
  assert.equal(parseReaderHash("#/judgment/by-name?case=%20"), null);
  assert.equal(parseReaderHash(`#/judgment/by-name?case=${"A".repeat(CASE_NAME_MAX_CHARS + 1)}`), null);
});

test("export: the whole judgment, each format", () => {
  assert.equal(exportQuery({ docId: "1983_2_690_698", format: "docx" }), "/judgments/export?doc_id=1983_2_690_698&format=docx");
  assert.equal(exportQuery({ docId: "S_2003_3_528_537", format: "txt" }), "/judgments/export?doc_id=S_2003_3_528_537&format=txt");
  assert.equal(exportQuery({ docId: "1983_2_690_698" }), "/judgments/export?doc_id=1983_2_690_698&format=docx");
});

test("export: chosen blocks", () => {
  const path = exportQuery({ docId: "1983_2_690_698", format: "txt", keys: ["para-3", "para-4", "op2-para-1", "intro"] });
  assert.equal(path, "/judgments/export?doc_id=1983_2_690_698&format=txt&keys=para-3%2Cpara-4%2Cop2-para-1%2Cintro");
  const params = new URLSearchParams(path.split("?")[1]);
  assert.equal(params.get("keys"), "para-3,para-4,op2-para-1,intro");
  assert.equal(new URLSearchParams(exportQuery({ docId: "1952_1_567_572", keys: new Set(["part-2"]) }).split("?")[1]).get("keys"), "part-2");
});

test("export: nothing valid to ask for gives null", () => {
  assert.equal(exportQuery({ docId: "1983_2_690_698", format: "pdf" }), null);
  assert.equal(exportQuery({ docId: "../etc", format: "txt" }), null);
  assert.equal(exportQuery({ docId: "", format: "txt" }), null);
  assert.equal(exportQuery({ docId: "1983_2_690_698", keys: [] }), null);
  assert.equal(exportQuery({ docId: "1983_2_690_698", keys: ["para-1", "other-report"] }), null);
  assert.equal(exportQuery({ docId: "1983_2_690_698", keys: ["para-1", "para-1"] }), null);
  assert.equal(exportQuery({ docId: "1983_2_690_698", keys: ["para-1,para-2"] }), null);
  assert.equal(exportQuery({ docId: "1983_2_690_698", keys: ["<b>"] }), null);
  const many = Array.from({ length: EXPORT_MAX_KEYS + 1 }, (_, i) => `para-${i + 1}`);
  assert.equal(exportQuery({ docId: "1983_2_690_698", keys: many }), null);
  assert.ok(exportQuery({ docId: "1983_2_690_698", keys: many.slice(0, EXPORT_MAX_KEYS) }));
});

test("export: file names match the server's", () => {
  assert.equal(exportFileName("1983_2_690_698", "docx"), "1983_2_690_698.docx");
  assert.equal(exportFileName("1983_2_690_698", "txt", true), "1983_2_690_698_selected.txt");
  assert.equal(exportFileName("../a b", "txt"), "ab.txt");
  assert.equal(exportFileName("", "exe"), "judgment.docx");
});

test("export: the next report's text cannot be chosen", () => {
  assert.equal(isExportable(PARA_3), true);
  assert.equal(isExportable({ key: "intro", kind: "intro" }), true);
  assert.equal(isExportable({ key: "other-report", kind: "other_report" }), false);
  assert.equal(isExportable(null), false);
});
