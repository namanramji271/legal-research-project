import { useCallback, useEffect, useState } from "react";
import { API_BASE, authFetch } from "../api";
import { apiError, errorState } from "../apiErrors.js";
import { reportResponses, useService } from "../serviceState.js";
import PageHeader from "../components/PageHeader.jsx";
import { ResultRow, SkeletonRows } from "../components/ResultParts.jsx";
import { ErrorNotice, SavedNote, ServiceChip } from "../components/ServiceStatus.jsx";
import StatusLine from "../components/StatusLine.jsx";
import { splitCaseName } from "../utils/caseName.js";

/**
 * Counter-arguments (a flow launched from Search's case file): for each selected case, Gemini writes
 * a search query for the opposite position, and the production retriever runs it. The rows are what
 * that search returned; nothing checks that they actually oppose the case, and the page says so.
 */
export default function CounterArgumentsPage({ caseNames, onBack, onOpenSection }) {
  const report = useService();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [results, setResults] = useState([]);
  const [attempt, setAttempt] = useState(0);
  const [expanded, setExpanded] = useState({});

  const load = useCallback(
    async (isCancelled) => {
      setLoading(true);
      setError(null);
      setResults([]);
      try {
        const response = await authFetch(`${API_BASE}/documents/counter-arguments`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ case_names: caseNames }),
        });
        if (!response.ok) throw await apiError(response, "Counter-arguments failed");
        const data = await response.json();
        if (isCancelled()) return;
        const items = Array.isArray(data.results) ? data.results : [];
        reportResponses(report, items);
        setResults(items);
      } catch (err) {
        if (isCancelled()) return;
        const state = errorState(err, "Counter-arguments could not be loaded.");
        if (state.busy) report("busy");
        setError(state);
      } finally {
        if (!isCancelled()) setLoading(false);
      }
    },
    [caseNames, report]
  );

  useEffect(() => {
    let cancelled = false;
    load(() => cancelled);
    return () => {
      cancelled = true;
    };
  }, [load, attempt]);

  const count = caseNames.length;

  return (
    <section className="work counter-page">
      <PageHeader
        title="Counter-arguments"
        purpose={`Precedent that may cut against ${count === 1 ? "the case" : `the ${count} cases`} in your case file, to test ${count === 1 ? "it" : "them"} before relying on ${count === 1 ? "it" : "them"}.`}
        back={{ label: "Back to results", onClick: onBack }}
        aside={<ServiceChip />}
      />

      {loading && (
        <div>
          <p className="wait-line" role="status">
            Writing a search for the opposite position, then searching the collection…
          </p>
          <SkeletonRows count={3} />
        </div>
      )}

      {error && (
        <ErrorNotice
          error={error}
          what="Counter-arguments"
          onRetry={() => setAttempt((n) => n + 1)}
          extra={
            <button type="button" className="btn-quiet btn-sm" onClick={onBack}>
              Back to results
            </button>
          }
        />
      )}

      {!loading && !error && results.length > 0 && (
        <>
          <StatusLine level="info">
            Found by searching for the opposite position, ranked by keyword relevance (BM25). Not checked to actually
            oppose the case: read each one before relying on it.
          </StatusLine>
          {results.map((item, groupIndex) => {
            const headingId = `counter-h-${groupIndex}`;
            const cases = Array.isArray(item.counter_cases) ? item.counter_cases : [];
            return (
              <section key={item.case_name || groupIndex} className="counter-group" aria-labelledby={headingId}>
                <h2 id={headingId} className="block-title">
                  <span className="counter-against">Against</span> {splitCaseName(item.case_name).title}
                </h2>
                {item.counter_query && (
                  <p className="counter-query">
                    <span className="counter-query-label">Searched for</span>{" "}
                    <q className="counter-query-text">{item.counter_query}</q>
                  </p>
                )}
                <SavedNote response={item} what="search query" />
                {cases.length > 0 ? (
                  <ol className="result-list">
                    {cases.map((cc) => (
                      <ResultRow
                        key={cc.case_name}
                        result={cc}
                        expanded={Boolean(expanded[`${groupIndex}:${cc.case_name}`])}
                        onToggleExpand={() =>
                          setExpanded((prev) => ({
                            ...prev,
                            [`${groupIndex}:${cc.case_name}`]: !prev[`${groupIndex}:${cc.case_name}`],
                          }))
                        }
                        onOpenSection={onOpenSection}
                      />
                    ))}
                  </ol>
                ) : (
                  <StatusLine level="notice" word="Nothing found.">
                    That search returned no other judgment in the collection.
                  </StatusLine>
                )}
              </section>
            );
          })}
        </>
      )}

      {!loading && !error && results.length === 0 && (
        <StatusLine level="notice" word="Nothing to show.">
          The selected cases returned no results. Go back to the results and pick again.
        </StatusLine>
      )}
    </section>
  );
}
