// Display helpers for result lists (Search): which words count as the reader's, and when rows share sections.

// Code labels are never shown as "matched" words: they come from the translated query or the
// mapping page's query, not from what the reader typed.
export const NOT_USER_WORDS = new Set(["ipc", "bns", "section", "sections", "s"]);

/** The words the reader typed, as BM25 tokenizes them (lower case, letters and digits). */
export function typedWords(query) {
  return new Set(
    String(query || "")
      .toLowerCase()
      .split(/[^a-z0-9]+/)
      .filter((w) => w && !NOT_USER_WORDS.has(w))
  );
}

/** One key for a row's sections, so a list can tell when every row cites the same ones. */
export function sectionsKey(result) {
  const items = Array.isArray(result?.bns_equivalents) && result.bns_equivalents.length
    ? result.bns_equivalents.map((e) => `${e.ipc}>${e.bns ?? ""}`)
    : (result?.ipc_sections || []).map(String);
  return items.join("|");
}
