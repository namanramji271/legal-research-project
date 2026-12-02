import { useEffect } from "react";
import PageHeader from "../components/PageHeader.jsx";
import {
  ANNOTATION,
  CONSISTENCY,
  CORPUS,
  EVAL_FOOTNOTE,
  MAPPING,
  QA_CHECK,
  SEARCH_EVAL,
  V1,
} from "../evidence.js";

// The /ask pipeline as the backend runs it (qa.ask_question, search.retrieve_cases,
// query_translation.translate_query, qa.classify_citations). Checked against the code, not docs.
const ASK_STEPS = [
  {
    label: "Question",
    note: "Your question as typed. A follow-up is searched together with the previous question, so it keeps that topic.",
  },
  {
    label: "BNS → IPC translation",
    note: "An explicit BNS reference such as “BNS 103(1)” is replaced by its IPC number for retrieval, because the judgments use IPC numbers. On by default.",
  },
  {
    label: "Keyword retrieval",
    detail: "BM25 + stopwords, 5 judgments",
    note: `The ${CORPUS.passages} passages are ranked with BM25, ignoring common words; the best passage of each of the top 5 judgments is kept.`,
  },
  {
    label: "Answer from retrieved text",
    detail: "Gemini",
    note: "Gemini receives your question as typed, the full text of those 5 passages and a note on the BNS → IPC numbers, and is told to answer only from them. A question asked before may be answered from a saved copy, labelled with its date.",
  },
  {
    label: "Citation check",
    note: "Every case citation in the answer (case names and S.C.R., AIR or SCC citations) is matched against the 5 retrieved judgments.",
  },
  {
    label: "Answer with trust status",
    note: "Marked as checked only when no citation is left unmatched; anything unmatched is listed, never hidden.",
  },
];

export default function HowItWorksPage({ anchor }) {
  // Deep links from method-note links ("how-it-works#search") scroll to their section.
  useEffect(() => {
    if (!anchor) {
      window.scrollTo({ top: 0 });
      return;
    }
    const target = document.getElementById(anchor);
    if (target) {
      target.scrollIntoView({ block: "start" });
      target.focus({ preventScroll: true });
    }
  }, [anchor]);

  const categories = QA_CHECK.categories.map((c) => `${c.count} ${c.label}`).join(", ");

  return (
    <article className="lookup-page how-page">
      <PageHeader
        title="How it works"
        purpose="What the collection covers, how answers and search results are produced, and how each part was tested."
      />

      <section className="how-section" aria-labelledby="how-covers">
        <h2 id="how-covers">What this tool covers</h2>
        <p>
          {CORPUS.judgments} {CORPUS.court} of India judgments on murder and culpable homicide (IPC 299–304) and
          private defence (IPC 96–106), split into {CORPUS.passages} searchable passages and built from the{" "}
          {CORPUS.sourceDatasets} datasets. All were decided before the Bharatiya Nyaya Sanhita (BNS), so they cite
          IPC numbers.
        </p>
        <p>
          Other offences, High Court judgments and judgments under the BNS are not covered. Questions outside the
          collection are declined, not answered from memory.
        </p>
      </section>

      <section className="how-section" aria-labelledby="how-answer">
        <h2 id="how-answer">How an answer is made</h2>
        <figure className="how-pipeline">
          <ol className="how-pipeline-rail" aria-label="Steps from question to answer">
            {ASK_STEPS.map((step, index) => (
              <li key={step.label} className="how-pipeline-step">
                <span className="how-pipeline-index" aria-hidden="true">
                  {index + 1}
                </span>
                <span className="how-pipeline-label">
                  {step.label}
                  {step.detail && <span className="how-pipeline-detail">{step.detail}</span>}
                </span>
              </li>
            ))}
          </ol>
          <figcaption className="visually-hidden">The Ask pipeline, in order; each step is described below.</figcaption>
        </figure>
        <ol className="how-steps">
          {ASK_STEPS.map((step) => (
            <li key={step.label}>
              <strong>{step.label}.</strong> {step.note}
            </li>
          ))}
        </ol>
        <p className="how-search-note">
          <strong>Search</strong> uses the same translation and retrieval steps, but returns up to 15 judgments, each
          with its best matching passage, and skips Gemini and the citation check: it shows the judgments
          themselves.
        </p>
      </section>

      <section className="how-section" aria-labelledby="search-title" id="search" tabIndex={-1}>
        <h2 id="search-title">Search method</h2>
        <p>
          Search was tested against results graded by hand. {SEARCH_EVAL.metric} measures the top five results: 1.0
          means the five best judgments came back in the best order. On {SEARCH_EVAL.questions} hand-judged test
          questions, keyword search (BM25 + stopwords) scored {SEARCH_EVAL.bm25} and BGE-M3 embeddings scored{" "}
          {SEARCH_EVAL.bgeM3}.
        </p>
        <p className="how-caveat">
          The difference is not statistically significant (p = {SEARCH_EVAL.p}). We don't claim BM25 is better,
          only that it is not worse, and it is simpler, so it is the method in use.
        </p>
        <p>
          The grades are reliable: {ANNOTATION.annotators} people judged the same {ANNOTATION.results} results
          independently and agreed strongly (Cohen's κ = {ANNOTATION.kappa}). Grades and questions:{" "}
          <code>{SEARCH_EVAL.source}</code>.
        </p>
      </section>

      <section className="how-section" aria-labelledby="translation-title" id="translation" tabIndex={-1}>
        <h2 id="translation-title">BNS → IPC translation</h2>
        <p>
          The same number can mean different things in the two codes. BNS 103 is punishment for murder; IPC 103 is
          when the right of private defence of property extends to causing death. Searched as written, “Section 103
          BNS” finds judgments about private defence, so a BNS reference is searched with its IPC number.
        </p>
        <p>
          We asked {CONSISTENCY.total} test questions twice, once in BNS wording and once in IPC wording.{" "}
          {CONSISTENCY.withTranslation} of {CONSISTENCY.total} returned identical top-5 results with translation,
          against {CONSISTENCY.withoutTranslation} of {CONSISTENCY.total} without (BM25 + stopwords).
        </p>
        <p className="how-caveat">
          The other {CONSISTENCY.total - CONSISTENCY.withTranslation} still differ: translation makes results
          consistent more often, not always.
        </p>
      </section>

      <section className="how-section" aria-labelledby="answers-title" id="answers" tabIndex={-1}>
        <h2 id="answers-title">Answers and the citation check</h2>
        <p>
          The citation check looks for every case citation in an answer and checks that it is one of the
          judgments the answer was written from. A citation that matches none is listed as not found. A citation
          that appears only inside a retrieved judgment's text (a precedent it quotes), or only in your own
          question, is listed separately.
        </p>
        <p className="how-caveat">
          It checks citations, not reasoning: it does not test whether the legal statements in an answer are
          correct.
        </p>
        <p>
          The QA check v2 asked {QA_CHECK.questions} questions through the production answer path ({categories};{" "}
          {QA_CHECK.model}). It found {QA_CHECK.fabricatedCitations} fabricated citations. All {QA_CHECK.passed}{" "}
          passed the final rules, and {QA_CHECK.passedStrict} of {QA_CHECK.questions} passed the strict rules,
          including {QA_CHECK.trapsPassedStrict} of {QA_CHECK.traps} trap questions built to tempt the system into
          inventing a case.
        </p>
        <p>
          The out-of-scope rule was relaxed after the first run: an out-of-scope answer now passes if it declines
          and has no unverified citations, even when it quotes a retrieved case. Under the first run's stricter
          rule, {QA_CHECK.outOfScopeStrict} of the{" "}
          {QA_CHECK.categories.find((c) => c.label === "out of scope").count} out-of-scope questions pass. Two other changes were made after the first run: the checker skips markdown
          labels that only look like party names, and one more way of declining is recognised. Summary:{" "}
          <code>{QA_CHECK.source}</code>.
        </p>
      </section>

      <section className="how-section" aria-labelledby="mapping-title" id="mapping" tabIndex={-1}>
        <h2 id="mapping-title">IPC ↔ BNS mapping</h2>
        <p>
          The lookup table has {MAPPING.tableRows} IPC ↔ BNS mappings for the sections this collection covers, and{" "}
          {MAPPING.confirmedExtras} more confirmed mappings (IPC 34 → BNS 3(5) and IPC 149 → BNS 190) are used in
          translation. The official texts shown side by side come from India Code.
        </p>
      </section>

      <section className="how-section" aria-labelledby="v1-title">
        <h2 id="v1-title">Earlier version (v1)</h2>
        <p>
          An earlier baseline used {V1.judgments} ILDC judgments ({V1.chunks} indexed passages). Its BM25
          retrieval evaluation reached a mean reciprocal rank (MRR) of {V1.mrr}, and it produced{" "}
          {V1.fabricatedCitations} fabricated citations across {V1.qaQuestions} QA test questions, including{" "}
          {V1.qaOutOfScope} deliberately out of scope. These numbers describe v1 only.
        </p>
      </section>

      <footer className="how-footer">
        <p>Built with FastAPI, React, Gemini, SQLite.</p>
        <p>{EVAL_FOOTNOTE}</p>
      </footer>
    </article>
  );
}
