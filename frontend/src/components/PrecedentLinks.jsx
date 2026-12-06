import { useEffect, useState } from "react";
import { API_BASE, authFetch } from "../api.js";
import { apiError, errorState } from "../apiErrors.js";
import {
  EMPTY_CITED_BY, EMPTY_CITES, EMPTY_OUTSIDE, SOURCE_NOTE, entryTitle, judgmentHref, linksQuery, panelCounts, panelSummary,
} from "../utils/precedentLinks.js";
import { ErrorNotice } from "./ServiceStatus.jsx";

/** The paragraph links after an entry: "at para 2 · para 3". */
function Places({ docId, paragraphs, of }) {
  if (!paragraphs?.length) return null;
  return (
    <span className="jr-links-at">
      <span aria-hidden="true">at </span>
      <span className="visually-hidden">Cited at </span>
      {paragraphs.map((p, i) => (
        <span key={p.key}>
          {i > 0 && <span aria-hidden="true"> · </span>}
          <a className="jr-links-place" href={judgmentHref(docId, p.key)} aria-label={`${p.label || "the opening"} of ${of}`}>
            {p.label || "opening"}
          </a>
        </span>
      ))}
    </span>
  );
}

function Entry({ entry, role, placesDocId, placesOf }) {
  const title = entryTitle(entry, role);
  return (
    <li className="jr-links-row">
      <a className="jr-links-title" href={judgmentHref(entry.doc_id)}>
        {title}
      </a>
      <span className="jr-links-cite">{entry.citation}</span>
      <Places docId={placesDocId || entry.doc_id} paragraphs={entry.paragraphs} of={placesOf || title} />
    </li>
  );
}

/**
 * Cites / cited by (feat/precedent-links), under the headnote in the judgment reader: judgments in
 * the collection this one cites (linked, with the paragraphs here that cite them), citations to
 * other law reports (listed, not linked) and judgments in the collection that cite this one (linked
 * to the paragraph that cites it). Public: no party names, as in the reader's heading.
 */
export default function PrecedentLinks({ docId, role }) {
  const [state, setState] = useState({ status: "loading", data: null, error: null });
  const [attempt, setAttempt] = useState(0);
  const path = linksQuery(docId);

  useEffect(() => {
    if (!path) return undefined;
    let cancelled = false;
    setState({ status: "loading", data: null, error: null });
    authFetch(`${API_BASE}${path}`)
      .then(async (response) => {
        if (!response.ok) throw await apiError(response, "Finding cited judgments failed");
        return response.json();
      })
      .then((data) => !cancelled && setState({ status: "ready", data, error: null }))
      .catch((error) => !cancelled && setState({ status: "error", data: null, error: { ...errorState(error), status: error.status } }));
    return () => {
      cancelled = true;
    };
  }, [path, attempt]);

  if (!path || (state.status === "error" && state.error.status === 404)) return null;
  const plain = role === "public";

  if (state.status !== "ready") {
    return (
      <section className="jr-links" aria-label="Cases cited and citing">
        {state.status === "loading" ? (
          <p className="jr-links-loading" role="status">Looking for cited judgments…</p>
        ) : (
          <ErrorNotice error={state.error} what="The list of cited judgments" plain={plain} onRetry={() => setAttempt((n) => n + 1)} />
        )}
      </section>
    );
  }

  const { data } = state;
  const counts = panelCounts(data);
  const thisJudgment = "this judgment";
  return (
    <details className="jr-links">
      <summary>
        <span className="jr-links-name">Cases cited and citing</span>
        <span className="jr-links-sum">{panelSummary(data)}</span>
      </summary>
      <div className="jr-links-body">
        <p className="jr-links-note">{SOURCE_NOTE}</p>
        <div className="jr-links-cols">
          <section aria-labelledby="jr-links-cites">
            <h2 id="jr-links-cites" className="jr-links-h">
              Cites <span className="jr-links-count">({counts.cites})</span>
            </h2>
            {counts.cites ? (
              <ul className="jr-links-list">
                {data.cites.in_corpus.map((e) => (
                  <Entry key={e.doc_id} entry={e} role={role} placesDocId={docId} placesOf={thisJudgment} />
                ))}
              </ul>
            ) : (
              <p className="jr-links-empty">{EMPTY_CITES}</p>
            )}
            <details className="jr-links-outside">
              <summary>
                Outside our collection <span className="jr-links-count">({counts.outside})</span>
              </summary>
              {counts.outside ? (
                <ul className="jr-links-list jr-links-list-plain">
                  {data.cites.outside.map((o) => (
                    <li key={o.citation} className="jr-links-row">
                      <span className="jr-links-cite is-outside">{o.citation}</span>
                      {o.parallel.length > 0 && <span className="jr-links-parallel">also {o.parallel.join(", ")}</span>}
                      <Places docId={docId} paragraphs={o.paragraphs} of={thisJudgment} />
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="jr-links-empty">{EMPTY_OUTSIDE}</p>
              )}
            </details>
          </section>
          <section aria-labelledby="jr-links-cited-by">
            <h2 id="jr-links-cited-by" className="jr-links-h">
              Cited by <span className="jr-links-count">({counts.citedBy})</span>
            </h2>
            {counts.citedBy ? (
              <ul className="jr-links-list">
                {data.cited_by.map((e) => (
                  <Entry key={e.doc_id} entry={e} role={role} />
                ))}
              </ul>
            ) : (
              <p className="jr-links-empty">{EMPTY_CITED_BY}</p>
            )}
          </section>
        </div>
      </div>
    </details>
  );
}
