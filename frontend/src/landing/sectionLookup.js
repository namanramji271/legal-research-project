// "Try a section number" (shape-plan 4.6.1): what a number means in EACH code, read from the rows
// GET /mapping/all serves (the same table the IPC <-> BNS page opens; no copy in the frontend).
// Pure functions, so the behaviour for 103, 34, 304A and 200 can be checked by script.

const PREFIX = /^(IPC|BNS|SECTION|SECS?\.?|S\.)\s*/;
const VALID = /^\d{1,3}[A-Z]?(\(\d+\))?$/;

/** "103(1)" -> "103"; "304a" -> "304A". */
export function baseNumber(section) {
  return String(section).toUpperCase().replace(/\(\d+\)$/, "");
}

function splitNumber(section) {
  const match = /^(\d+)([A-Z]*)$/.exec(baseNumber(section));
  return match ? [Number(match[1]), match[2]] : [NaN, ""];
}

/** The IPC sections the table maps, grouped in table order into runs: "299–304A, 96–106, 34 and 149". */
export function coverageText(rows) {
  const groups = [];
  for (const row of rows) {
    const [n] = splitNumber(row.ipc_section);
    const last = groups[groups.length - 1];
    if (last && (n === last.endNumber || n === last.endNumber + 1)) {
      last.end = row.ipc_section;
      last.endNumber = n;
    } else {
      groups.push({ start: row.ipc_section, end: row.ipc_section, endNumber: n });
    }
  }
  const parts = groups.map((g) => (g.start === g.end ? g.start : `${g.start}–${g.end}`));
  const joined = parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}` : parts[0] || "";
  return `IPC ${joined}`;
}

function titleFor(row, code) {
  // A confirmed extra maps to a sub-clause (BNS 3(5)) whose stored title is its parent's
  // ("General explanations"), so its own row title says more.
  if (row.confirmed_extra) return row.title;
  return (code === "IPC" ? row.ipc_title : row.bns_title) || row.title;
}

/**
 * Result for the typed text:
 *   { kind: "empty" } | { kind: "invalid" } | { kind: "none", number, count, coverage }
 *   | { kind: "found", number, collision, lines: [{ code, section, title, other, otherSection, mapped }] }
 */
export function lookUpSection(text, data) {
  const typed = String(text || "").trim().toUpperCase().replace(PREFIX, "").replace(/\s+/g, "");
  if (!typed) return { kind: "empty" };
  if (!VALID.test(typed)) return { kind: "invalid" };
  const number = baseNumber(typed);
  const rows = data.rows;

  const lines = [];
  for (const code of ["IPC", "BNS"]) {
    const column = code === "IPC" ? "ipc_section" : "bns_section";
    const row = rows.find((r) => baseNumber(r[column]) === number);
    if (row) {
      const other = code === "IPC" ? "BNS" : "IPC";
      lines.push({
        code,
        section: row[column],
        title: titleFor(row, code),
        other,
        otherSection: code === "IPC" ? row.bns_section : row.ipc_section,
        mapped: true,
      });
      continue;
    }
    const stored = (data.unmapped_sections || []).find((s) => s.code === code && baseNumber(s.section) === number);
    lines.push(stored
      ? { code, section: stored.section, title: stored.title, mapped: false }
      : { code, section: number, title: null, mapped: false });
  }

  if (!lines.some((line) => line.mapped)) {
    return { kind: "none", number, count: rows.length, coverage: coverageText(rows) };
  }
  const collision = (data.collisions || []).find((c) => c.number === number) || null;
  return { kind: "found", number, collision, lines };
}
