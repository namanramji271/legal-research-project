import StatusLine from "./StatusLine.jsx";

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
              <li key={citation}>{citation}</li>
            ))}
          </ul>
        </StatusLine>
      )}
      {viaSources.length > 0 && (
        <div className="citation-via">
          <p className="citation-via-label">{sourceLabel}</p>
          <ul className="citation-list">
            {viaSources.map((citation) => (
              <li key={citation}>{citation}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
