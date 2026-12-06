// node --test (npm test): section checker helpers.
import assert from "node:assert/strict";
import { test } from "node:test";
import { codeClass, codeName, highlightSegments, isCheckableFile, summaryLine } from "./sectionCheck.js";

const joined = (runs) => runs.map((r) => r.text).join("");

test("highlight: marks each reference and keeps the text whole", () => {
  const text = "Case u/s 302/34 IPC and Section 103(1) BNS.";
  const refs = [
    { index: 0, code: "IPC", offset: 5, length: 14 },
    { index: 1, code: "BNS", offset: 24, length: 18 },
  ];
  const runs = highlightSegments(text, refs);
  assert.equal(joined(runs), text);
  assert.deepEqual(runs.filter((r) => r.ref).map((r) => [r.text, r.ref.code]), [
    ["u/s 302/34 IPC", "IPC"],
    ["Section 103(1) BNS", "BNS"],
  ]);
});

test("highlight: unsorted, overlapping, empty and out-of-range references are handled", () => {
  const text = "Section 302 IPC";
  const runs = highlightSegments(text, [
    { index: 1, code: "IPC", offset: 8, length: 3 }, // inside the first: skipped
    { index: 0, code: "IPC", offset: 0, length: 15 },
    { index: 2, code: "BNS", offset: 40, length: 3 }, // past the end
    { index: 3, code: "BNS", offset: 2, length: 0 }, // empty
    { index: 4, code: "BNS", offset: -1, length: 2 },
  ]);
  assert.deepEqual(runs, [{ text, ref: { index: 0, code: "IPC" } }]);
});

test("highlight: a reference running past the end is cut at the end", () => {
  const runs = highlightSegments("see s. 302", [{ index: 0, code: "unstated", offset: 4, length: 20 }]);
  assert.deepEqual(runs.map((r) => r.text), ["see ", "s. 302"]);
});

test("highlight: code-point offsets from the API land right after an emoji", () => {
  const text = "😀 Section 302 IPC";
  // Python counts the emoji as one character: "Section" starts at 2.
  const runs = highlightSegments(text, [{ index: 0, code: "IPC", offset: 2, length: 15 }]);
  assert.equal(runs[1].text, "Section 302 IPC");
  assert.equal(joined(runs), text);
});

test("highlight: no references, or no text", () => {
  assert.deepEqual(highlightSegments("plain words", []), [{ text: "plain words", ref: null }]);
  assert.deepEqual(highlightSegments("", [{ index: 0, code: "IPC", offset: 0, length: 3 }]), [{ text: "", ref: null }]);
  assert.deepEqual(highlightSegments(null), [{ text: "", ref: null }]);
});

test("summary line, code names, files and classes", () => {
  assert.equal(
    summaryLine({ sections: 4, mentions: 5, IPC: 2, BNS: 1, unstated: 1, other: 0 }),
    "Found 4 sections (5 mentions): 2 IPC, 1 BNS, 1 code not stated.",
  );
  assert.equal(summaryLine({ sections: 1, mentions: 1, other: 1 }), "Found 1 section (1 mention): 1 other Act.");
  assert.equal(summaryLine({ sections: 0 }), "");
  assert.equal(codeName("IPC", true), "Indian Penal Code (IPC)");
  assert.equal(codeName("BNS"), "BNS");
  assert.ok(isCheckableFile("FIR.PDF") && isCheckableFile("notes.txt"));
  assert.ok(!isCheckableFile("photo.jpg") && !isCheckableFile("txt"));
  assert.equal(codeClass("IPC"), "chk-ipc");
  assert.equal(codeClass("unstated"), "chk-unstated");
  assert.equal(codeClass("other"), "chk-other");
});
