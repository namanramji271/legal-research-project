import { useEffect, useState } from "react";
import { ANNOTATION, CONSISTENCY, SEARCH_EVAL } from "../evidence.js";
import { prefersReducedMotion } from "../landing/motion.js";

/**
 * Evidence popover contents for the app (shape-plan 2.6, 2.7, 4.1; preview D S3 and S5). Each body
 * mounts on open (Popover `mountOnOpen`), so its visual plays once per open; reduced motion shows
 * the end state. Numbers come only from evidence.js. The landing keeps its own dots (Phase 2).
 */

function MethodNotes({ anchor, onNavigate }) {
  if (!onNavigate) return null;
  return (
    <a
      className="ev-more"
      href={`#how-it-works-${anchor}`}
      onClick={(event) => {
        event.preventDefault();
        onNavigate(`how-it-works#${anchor}`);
      }}
    >
      Method notes →
    </a>
  );
}

/** S3: "How translation helps": 30 dots, 4/30 -> 24/30 once per open, with an off/on toggle. */
export function TranslationEvidence({ onNavigate }) {
  const { total, withTranslation: on, withoutTranslation: off } = CONSISTENCY;
  const reduced = prefersReducedMotion();
  const [state, setState] = useState(reduced ? "on" : "off");

  useEffect(() => {
    if (reduced) return undefined;
    const timer = setTimeout(() => setState("on"), 350);
    return () => clearTimeout(timer);
  }, [reduced]);

  const n = state === "on" ? on : off;
  return (
    <>
      <p>
        So a BNS question is searched with its IPC number. We asked {total} test questions twice, once in BNS wording and
        once in IPC wording.
      </p>
      <div className="ev-seg" role="group" aria-label="BNS to IPC translation">
        {[
          ["off", "Translation off"],
          ["on", "Translation on"],
        ].map(([value, text]) => (
          <button key={value} type="button" className="ev-seg-btn" aria-pressed={state === value} onClick={() => setState(value)}>
            {text}
          </button>
        ))}
      </div>
      <div className="ev-dots" data-state={state} aria-hidden="true">
        {Array.from({ length: total }, (_, i) => (
          <span key={i} className={`ev-dot${i < n ? " is-on" : ""}`} style={{ "--i": Math.max(0, i - off) }} />
        ))}
      </div>
      <p className="ev-count" aria-live="polite">
        <strong>
          {n} of {total}
        </strong>{" "}
        questions gave identical top-5 results for BNS and IPC wording {state === "on" ? "with" : "without"} BNS→IPC
        translation (BM25 + stopwords).
      </p>
      <p className="ev-caveat">
        The other {total - on} still differ: translation makes results consistent more often, not always.
      </p>
      <MethodNotes anchor="translation" onNavigate={onNavigate} />
    </>
  );
}

/** S5: "Why this search method?": nDCG@5 bars grow once per open (700ms); reduced motion static. */
export function SearchMethodEvidence({ onNavigate }) {
  const rows = [
    { name: "BM25 + stopwords", note: "keyword search, in use", value: SEARCH_EVAL.bm25, chosen: true },
    { name: "BGE-M3", note: "AI embeddings", value: SEARCH_EVAL.bgeM3, chosen: false },
  ];
  return (
    <>
      <p>
        We tested search methods against cases graded by hand. Keyword search (BM25) did at least as well as the
        AI-embedding method, so we use the simpler one.
      </p>
      <figure className="ev-bars" aria-label={`${SEARCH_EVAL.metric}: BM25 ${SEARCH_EVAL.bm25}, BGE-M3 ${SEARCH_EVAL.bgeM3}`}>
        {rows.map((row) => (
          <div key={row.name} className={`ev-bar-row${row.chosen ? " is-chosen" : ""}`}>
            <span className="ev-bar-name">
              {row.name}
              <small>{row.note}</small>
            </span>
            <span className="ev-bar-track" aria-hidden="true">
              <span className="ev-bar-fill" style={{ "--v": row.value }} />
            </span>
            <span className="ev-bar-value">{row.value}</span>
          </div>
        ))}
        <div className="ev-bar-scale" aria-hidden="true">
          <span>0</span>
          <span>0.5</span>
          <span>1.0</span>
        </div>
      </figure>
      <p>
        {SEARCH_EVAL.metric}: {SEARCH_EVAL.bm25} vs {SEARCH_EVAL.bgeM3}, on {SEARCH_EVAL.questions} hand-judged test
        questions. 1.0 means the 5 best cases came back in the best order.
      </p>
      <p className="ev-caveat">
        The difference is not statistically significant (p = {SEARCH_EVAL.p}). We don&apos;t claim BM25 is better, only
        that it&apos;s not worse.
      </p>
      <p>
        The grades are reliable: {ANNOTATION.annotators} people judged the same {ANNOTATION.results} results
        independently and agreed strongly (Cohen&apos;s κ = {ANNOTATION.kappa}).
      </p>
      <MethodNotes anchor="search" onNavigate={onNavigate} />
    </>
  );
}
