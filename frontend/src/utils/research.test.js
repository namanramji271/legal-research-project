// node --test (npm test): My research helpers.
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  EMPTY_TEXT, RESEARCH_PATHS, fileNameFrom, folderNameError, itemCount, itemHref, itemTitle, memoFileName, noteCount,
  refKey, saveBody,
} from "./research.js";

const JUDGMENT = { kind: "judgment", doc_id: "1983_2_690_698", title: "ANIL versus STATE OF BIHAR", year: 1983, available: true };
const PARA = { ...JUDGMENT, kind: "paragraph", key: "para-12", moved: false };
const MAPPING = { kind: "mapping", ipc: "302", bns: "103(1)", mapping_title: "Murder", available: true };

test("ref keys match the backend", () => {
  assert.equal(refKey({ kind: "judgment", docId: "1983_2_690_698" }), "judgment:1983_2_690_698");
  assert.equal(refKey({ kind: "paragraph", docId: "1983_2_690_698", key: "para-12" }), "paragraph:1983_2_690_698#para-12");
  assert.equal(refKey({ kind: "mapping", ipc: "304a", bns: "106(1)" }), "mapping:304A|106(1)");
});

test("save bodies", () => {
  assert.deepEqual(saveBody({ kind: "judgment", docId: "x_1" }), { kind: "judgment", doc_id: "x_1" });
  assert.deepEqual(saveBody({ kind: "paragraph", docId: "x_1", key: "para-2" }), { kind: "paragraph", doc_id: "x_1", key: "para-2" });
  assert.deepEqual(saveBody({ kind: "mapping", ipc: "302", bns: "103(1)" }), { kind: "mapping", ipc: "302", bns: "103(1)" });
});

test("titles by role", () => {
  assert.equal(itemTitle(JUDGMENT, "lawyer"), "Anil v. State of Bihar");
  assert.equal(itemTitle(PARA, "public"), "A Supreme Court judgment, decided 1983");
  assert.equal(itemTitle({ ...JUDGMENT, available: false, title: null, year: null }, "judge"), "A Supreme Court judgment");
  assert.equal(itemTitle(MAPPING, "public"), "IPC 302 → BNS 103(1): Murder");
});

test("links: reader at the paragraph; none for mappings, gone or bad ids", () => {
  assert.equal(itemHref(JUDGMENT), "#/judgment/1983_2_690_698");
  assert.equal(itemHref(PARA), "#/judgment/1983_2_690_698/para-12");
  assert.equal(itemHref({ ...PARA, moved: true }), "#/judgment/1983_2_690_698");
  assert.equal(itemHref({ ...JUDGMENT, available: false }), null);
  assert.equal(itemHref(MAPPING), null);
  assert.equal(itemHref({ ...JUDGMENT, doc_id: "../x" }), null);
});

test("folder names", () => {
  const folders = [{ id: 1, name: "My research" }, { id: 2, name: "Private defence" }];
  assert.equal(folderNameError("  ", folders), "Give the folder a name.");
  assert.equal(folderNameError("x".repeat(81), folders), "Use at most 80 characters.");
  assert.equal(folderNameError("x".repeat(80), folders), "");
  assert.equal(folderNameError("private   DEFENCE", folders), "You already have a folder with that name.");
  assert.equal(folderNameError("Private defence", folders, 2), "");
});

test("counts, paths and the empty state", () => {
  assert.equal(itemCount(1), "1 item");
  assert.equal(itemCount(0), "0 items");
  assert.equal(noteCount("abc"), "3 / 2,000");
  assert.equal(RESEARCH_PATHS.exportFolder(4, "txt"), "/research/folders/4/export?format=txt");
  assert.equal(RESEARCH_PATHS.exportFolder(4, "pdf"), "/research/folders/4/export?format=docx");
  assert.equal(RESEARCH_PATHS.item("7; drop"), "/research/items/NaN");
  assert.equal(EMPTY_TEXT, "Nothing saved yet. Use Save in a judgment or the IPC ↔ BNS page.");
});

test("memo file names, with the empty-slug fallback", () => {
  const day = new Date(2026, 11, 6);
  assert.equal(memoFileName("Private defence: IPC 96-106", "docx", day), "research_private-defence-ipc-96-106_2026-12-06.docx");
  assert.equal(memoFileName("தனியார் பாதுகாப்பு", "txt", day), "research_2026-12-06.txt");
  assert.equal(fileNameFrom('attachment; filename="research_2026-12-06.txt"', "x.txt"), "research_2026-12-06.txt");
  assert.equal(fileNameFrom(null, "x.txt"), "x.txt");
});
