// Ctrl+K quick jump (shape-plan 4.6.2, D11): the options for what was typed, by role.
// Section numbers and collisions come from GET /mapping/all (the landing box's lookUpSection);
// nothing is hard-coded. A question is only filled into Ask, never sent. No search runs while
// typing: a case name becomes one "Search judgments for ..." option that runs when chosen.

import { lookUpSection } from "./landing/sectionLookup.js";
import { parseSectionInput } from "./mappingData.js";

const PAGES = {
  search: { label: "Search", hint: "Find judgments" },
  question: { label: "Ask", hint: "Ask a question about the judgments" },
  mapping: { label: "IPC ↔ BNS", hint: "Look up a section in either code" },
  upload: { label: "Upload", hint: "Summarise a document" },
  research: { label: "My research", hint: "Your saved judgments, paragraphs and mappings" },
  "how-it-works": { label: "How it works", hint: "Methods and numbers" },
};

const QUESTION = /\?\s*$|^(what|when|why|how|is|are|can|could|does|do|should|which|who|whether)\b/i;

export function isLawyerOrJudge(role) {
  return role === "lawyer" || role === "judge";
}

/** The pages a role can open, in its sidebar order (Search and Upload: lawyer and judge only). */
export function pagesFor(role) {
  const ids = isLawyerOrJudge(role)
    ? ["search", "question", "mapping", "upload", "research", "how-it-works"]
    : ["question", "mapping", "research", "how-it-works"];
  return ids.map((id) => ({
    id: `page-${id}`,
    kind: "page",
    label: `Go to ${PAGES[id].label}`,
    hint: PAGES[id].hint,
    action: { type: "page", page: id },
  }));
}

function sectionOptions(text, data) {
  const parsed = parseSectionInput(text);
  if (!parsed) return [];
  if (!data) {
    const code = parsed.code || "IPC";
    return [
      {
        id: `sec-${code}-${parsed.section}`,
        kind: "section",
        label: `Open ${code} ${parsed.section} in IPC ↔ BNS`,
        hint: "",
        action: { type: "section", code, section: parsed.section },
      },
    ];
  }
  const found = lookUpSection(parsed.code ? `${parsed.code} ${parsed.section}` : parsed.section, data);
  if (found.kind === "none") {
    const code = parsed.code || "IPC";
    return [
      {
        id: `sec-${code}-${found.number}`,
        kind: "section",
        label: `Look up ${code} ${found.number} in IPC ↔ BNS`,
        hint: `Not in this tool's table (it maps ${found.coverage})`,
        action: { type: "section", code, section: found.number },
      },
    ];
  }
  if (found.kind !== "found") return [];
  const lines = found.lines.filter((line) => (parsed.code ? line.code === parsed.code : line.mapped || line.title));
  return lines.map((line) => ({
    id: `sec-${line.code}-${line.section}`,
    kind: "section",
    label: `Open ${line.code} ${line.section} in IPC ↔ BNS`,
    hint: [line.title, line.mapped ? `${line.other} ${line.otherSection}` : "no counterpart in this tool"]
      .filter(Boolean)
      .join(" · "),
    collision: Boolean(found.collision),
    action: { type: "section", code: line.code, section: line.section },
  }));
}

/** Options for the typed text: sections first, then the question or name, then matching pages. */
export function buildOptions(text, role, data) {
  const value = String(text || "").trim();
  const pages = pagesFor(role);
  if (!value) return pages;

  const options = sectionOptions(value, data);
  if (options.length === 0 && value.length >= 3) {
    if (QUESTION.test(value)) {
      options.push({
        id: "ask-question",
        kind: "ask",
        label: `Ask: “${value}”`,
        hint: "Opens Ask with the question filled in; nothing is sent until you press Ask",
        action: { type: "ask", text: value },
      });
    } else if (isLawyerOrJudge(role)) {
      options.push({
        id: "search-name",
        kind: "search",
        label: `Search judgments for “${value}”`,
        hint: "Opens Search and runs it",
        action: { type: "search", query: value },
      });
    } else {
      options.push({
        id: "ask-about",
        kind: "ask",
        label: `Ask about “${value}”`,
        hint: "Opens Ask with the question filled in; nothing is sent until you press Ask",
        action: { type: "ask", text: `What did the Supreme Court decide in ${value}?` },
      });
    }
  }
  const lower = value.toLowerCase();
  const matching = pages.filter((p) => p.label.toLowerCase().includes(lower) || p.hint.toLowerCase().includes(lower));
  return [...options, ...matching];
}
