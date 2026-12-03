import StatusLine from "./StatusLine.jsx";

// Sentence words the checker's text can start with ("Referencing Mithu v. State of Punjab"); the
// same list as qa.py _LEADING_FILLER. Removed for display only.
const LEADING_FILLER = new Set([
  "in", "see", "as", "also", "cf", "per", "following", "the", "this", "then", "thus", "similarly",
  "likewise", "moreover", "however", "further", "unlike", "like", "compare", "and", "but", "here",
  "there", "where", "when", "while", "since", "because", "although", "applying", "relying",
  "referencing", "citing", "quoting",
]);

/** "Referencing Mithu v. State of Punjab" -> "Mithu v. State of Punjab" (display only). */
function withoutFiller(citation) {
  const words = String(citation || "").trim().split(/\s+/);
  let i = 0;
  // Only before a party name: never empty the text, and keep "The State of ..." when it is the name.
  while (i < words.length - 1 && LEADING_FILLER.has(words[i].toLowerCase().replace(/[.,:;]$/, "")) && words[i] !== "The") i += 1;
  return words.slice(i).join(" ");
}

/**
 * The citation checker's result for generated text (summaries, citation excerpt), in the status
 * system (shape-plan 2.1): unverified citations are Caution, listed and never hidden; precedents
 * that are quoted inside the source text are a quiet Info list. Renders nothing when there is
 * nothing to report. The checker itself (backend qa.classify_citations) is unchanged.
 */
export default function CitationCheck({
  check,
  sourceLabel = "Mentioned in the source judgments",
  notFoundText = "Not found in the text this was written from.",
}) {
  const unverified = Array.isArray(check?.unverified_citations) ? check.unverified_citations : [];
  const viaSources = Array.isArray(check?.cited_via_sources) ? check.cited_via_sources : [];
  if (unverified.length === 0 && viaSources.length === 0) return null;
  return (
    <div className="citation-check">
      {unverified.length > 0 && (
        <StatusLine level="caution" word={unverified.length === 1 ? "1 unverified citation." : `${unverified.length} unverified citations.`} as="div">
          {notFoundText} Don&apos;t rely on {unverified.length === 1 ? "it" : "them"} without checking.
          <ul className="citation-list">
            {unverified.map((citation) => (
              <li key={citation}>{withoutFiller(citation)}</li>
            ))}
          </ul>
        </StatusLine>
      )}
      {viaSources.length > 0 && (
        <div className="citation-via">
          <p className="citation-via-label">{sourceLabel}</p>
          <ul className="citation-list">
            {viaSources.map((citation) => (
              <li key={citation}>{withoutFiller(citation)}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
