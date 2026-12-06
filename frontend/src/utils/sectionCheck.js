// Section checker helpers (IPC <-> BNS "Check a document"): pure, tested with node --test.
import { toUtf16Index } from "./reader.js";

export const CHECK_MAX_CHARS = 20000;
export const CHECK_FILE_SUFFIXES = [".txt", ".pdf"];

/**
 * The runs of `text` for rendering, with the found references marked:
 * [{text, ref: null | {index, code}}]. The API's offsets count code points (Python); they are turned
 * into UTF-16 indexes here. A reference that is out of range, empty, or overlaps an earlier one is
 * skipped, so the runs always join back into `text`.
 */
export function highlightSegments(text, references = []) {
  const value = String(text ?? "");
  const spans = [];
  for (const ref of references || []) {
    const offset = Number(ref?.offset);
    const length = Number(ref?.length);
    if (!Number.isInteger(offset) || !Number.isInteger(length) || offset < 0 || length <= 0) continue;
    const from = toUtf16Index(value, offset);
    const to = toUtf16Index(value, offset + length);
    if (from >= value.length || to <= from) continue;
    spans.push({ from, to: Math.min(to, value.length), ref: { index: ref.index, code: ref.code } });
  }
  spans.sort((a, b) => a.from - b.from || b.to - a.to);
  const runs = [];
  let at = 0;
  for (const span of spans) {
    if (span.from < at) continue; // overlaps the previous mark
    if (span.from > at) runs.push({ text: value.slice(at, span.from), ref: null });
    runs.push({ text: value.slice(span.from, span.to), ref: span.ref });
    at = span.to;
  }
  if (at < value.length || runs.length === 0) runs.push({ text: value.slice(at), ref: null });
  return runs;
}

/** The code's name: "IPC" / "BNS", spelled out for the public role. */
export function codeName(code, plain = false) {
  if (!plain) return code;
  if (code === "IPC") return "Indian Penal Code (IPC)";
  if (code === "BNS") return "Bharatiya Nyaya Sanhita (BNS)";
  return code;
}

/** "Found 5 sections in 4 places: 3 IPC, 1 BNS, 1 code not stated." */
export function summaryLine(summary) {
  if (!summary || !summary.sections) return "";
  const parts = [];
  if (summary.IPC) parts.push(`${summary.IPC} IPC`);
  if (summary.BNS) parts.push(`${summary.BNS} BNS`);
  if (summary.unstated) parts.push(`${summary.unstated} code not stated`);
  if (summary.other) parts.push(`${summary.other} other Act`);
  const s = summary.sections === 1 ? "section" : "sections";
  const m = summary.mentions === 1 ? "mention" : "mentions";
  return `Found ${summary.sections} ${s} (${summary.mentions} ${m}): ${parts.join(", ")}.`;
}

/** Whether a picked file is one the checker reads (.txt or .pdf), by name. */
export function isCheckableFile(name) {
  const lower = String(name || "").toLowerCase();
  return CHECK_FILE_SUFFIXES.some((suffix) => lower.endsWith(suffix));
}

/** The class for a mark or row: chk-ipc, chk-bns, chk-unstated, chk-other. */
export function codeClass(code) {
  return `chk-${["IPC", "BNS", "unstated"].includes(code) ? code.toLowerCase() : "other"}`;
}
