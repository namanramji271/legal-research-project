/**
 * The citation checker's result for generated text, styled like /ask on the Q&A page:
 * unverified citations as a warning, precedents found in the source text as a neutral list.
 * Renders nothing when there is nothing to report.
 */
export default function CitationCheck({ check, sourceLabel = "Mentioned in the source judgments" }) {
  const unverified = Array.isArray(check?.unverified_citations) ? check.unverified_citations : [];
  const viaSources = Array.isArray(check?.cited_via_sources) ? check.cited_via_sources : [];
  if (unverified.length === 0 && viaSources.length === 0) return null;
  return (
    <div className="citation-check">
      {unverified.length > 0 && (
        <section className="question-section question-warning citation-check-section">
          <h2>Unverified citations</h2>
          <p className="citation-check-note">
            Not found among the compared cases or in the text the summary was generated from.
          </p>
          <ul className="question-list">
            {unverified.map((citation) => (
              <li key={citation}>{citation}</li>
            ))}
          </ul>
        </section>
      )}
      {viaSources.length > 0 && (
        <section className="question-section citation-check-section">
          <h2>{sourceLabel}</h2>
          <ul className="question-list">
            {viaSources.map((citation) => (
              <li key={citation}>{citation}</li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
