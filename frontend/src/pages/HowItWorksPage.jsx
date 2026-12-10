import { useEffect } from "react";
import { CitationsEvidence } from "../components/AskParts.jsx";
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
    note: "As typed. A follow-up is searched together with the previous question.",
  },
  {
    label: "BNS → IPC translation",
    note: "A BNS reference such as “BNS 103(1)” is searched as its IPC number, because the judgments use IPC numbers.",
  },
  {
    label: "Keyword retrieval",
    detail: "BM25 + stopwords",
    note: `The ${CORPUS.passages} passages are ranked by keyword match, ignoring common words; the best passage of each of the top 5 judgments is kept.`,
  },
  {
    label: "Answer from those passages",
    detail: "AI model",
    note: "The AI model (set by the server: an OpenRouter free model by default, or Gemini) gets your question and the 5 passages and is told to answer only from them. A question asked before may get a saved answer, labelled with its date.",
  },
  {
    label: "Citation check",
    note: "Every case citation in the answer is matched against the 5 judgments. Anything unmatched is listed above the answer, never hidden.",
  },
  {
    label: "Claim check",
    note: "Each statement in the answer is compared word by word with the passages it was written from and marked: ✓ closely matches, ◐ similar passage in different wording, ? no matching passage, – general statement. A statement whose passage credits the point to another case is marked ◐. This is word matching, not a legal check.",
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
        <p>{CORPUS.scopeLong}</p>
        <p>
          The judgments are split into {CORPUS.passages} searchable passages. Source: {CORPUS.source}; years shown
          are decision years, and citations keep the report volume&apos;s year as printed.
        </p>
        <p>
          Other offences, High Court judgments and offences tried under the BNS are not covered. Questions outside
          the collection are usually declined rather than answered from memory.
        </p>
      </section>

      <section className="how-section" aria-labelledby="how-answer">
        <h2 id="how-answer">How an answer is made</h2>
        <ol className="how-pipeline-rail" aria-label="Steps from question to answer">
          {ASK_STEPS.map((step, index) => (
            <li key={step.label} className="how-pipeline-step">
              <span className="how-pipeline-index" aria-hidden="true">
                {index + 1}
              </span>
              <span className="how-pipeline-body">
                <span className="how-pipeline-label">
                  {step.label}
                  {step.detail && <span className="how-pipeline-detail"> · {step.detail}</span>}
                </span>
                <span className="how-pipeline-note">{step.note}</span>
              </span>
            </li>
          ))}
        </ol>
        <p className="how-search-note">
          <strong>Search</strong> runs the same translation and retrieval, returns up to 15 judgments with their best
          passage, and makes no AI call.
        </p>
      </section>

      <section className="how-section" aria-labelledby="search-title" id="search" tabIndex={-1}>
        <h2 id="search-title">Search method</h2>
        <p>
          On {SEARCH_EVAL.questions} test questions graded by hand, keyword search (BM25 + stopwords) scored{" "}
          {SEARCH_EVAL.metric} {SEARCH_EVAL.bm25} and BGE-M3 embeddings {SEARCH_EVAL.bgeM3} ({SEARCH_EVAL.metric}: 1.0
          means the five best judgments came back in the best order).
        </p>
        <p className="how-caveat">
          The difference is not statistically significant (p = {SEARCH_EVAL.p}): BM25 is not worse and is simpler, so
          it is in use.
        </p>
        <p>
          {ANNOTATION.annotators} people graded the same {ANNOTATION.results} results independently and agreed
          strongly (Cohen&apos;s κ = {ANNOTATION.kappa}). Data: <code>{SEARCH_EVAL.source}</code>.
        </p>
      </section>

      <section className="how-section" aria-labelledby="translation-title" id="translation" tabIndex={-1}>
        <h2 id="translation-title">BNS → IPC translation</h2>
        <p>
          BNS 103 is murder; IPC 103 is private defence of property. Searched as written, “Section 103 BNS” finds
          private-defence judgments, so a BNS reference is searched with its IPC number.
        </p>
        <p>
          {CONSISTENCY.total} test questions were asked in BNS and in IPC wording: {CONSISTENCY.withTranslation} of{" "}
          {CONSISTENCY.total} returned the same top 5 with translation, {CONSISTENCY.withoutTranslation} without.
        </p>
        <p className="how-caveat">The other {CONSISTENCY.total - CONSISTENCY.withTranslation} still differ.</p>
      </section>

      <section className="how-section" aria-labelledby="answers-title" id="answers" tabIndex={-1}>
        <h2 id="answers-title">Answers and the citation check</h2>
        <p>
          Every case citation in an answer is checked against the judgments it was written from; one that matches none
          is listed as not found. A case quoted inside a retrieved judgment, or taken from your question, is listed
          separately.
        </p>
        <p className="how-caveat">
          It checks that each cited case was among the judgments used, not that the case says what the answer claims,
          and not whether the legal reasoning is correct.
        </p>
        <p>
          QA check v2: {QA_CHECK.questions} questions through the production answer path ({categories};{" "}
          {QA_CHECK.model}).
        </p>
        <div className="how-evidence">
          <CitationsEvidence />
        </div>
        <p>
          Rules changed after the first run: an out-of-scope answer now passes if it declines with no unverified
          citation, even when it quotes a retrieved case (under the first rule, {QA_CHECK.outOfScopeStrict} of{" "}
          {QA_CHECK.categories.find((c) => c.label === "out of scope").count} pass); the checker skips markdown labels
          that only look like party names; one more way of declining is recognised. Summary:{" "}
          <code>{QA_CHECK.source}</code>.
        </p>
      </section>

      <section className="how-section" aria-labelledby="mapping-title" id="mapping" tabIndex={-1}>
        <h2 id="mapping-title">IPC ↔ BNS mapping</h2>
        <p>
          The lookup table has {MAPPING.tableRows} IPC ↔ BNS mappings for the sections this collection covers, and{" "}
          {MAPPING.confirmedExtras} more confirmed mappings (IPC 34 → BNS 3(5) and IPC 149 → BNS 190) are used in
          translation. The official texts, and the word-by-word comparison of them, come from India Code.
        </p>
      </section>

      <section className="how-section" aria-labelledby="reader-title" id="reader" tabIndex={-1}>
        <h2 id="reader-title">Reading a judgment</h2>
        <p>
          Every result opens in the reader: the full judgment split into the court&apos;s numbered paragraphs (or our
          own numbered parts where the numbering is lost), with a copyable citation and pinpoint, a search box, and
          .docx/.txt download of the whole judgment or chosen passages. The law reporter&apos;s headnote is shown
          separately and is not the court&apos;s words.
        </p>
        <p>
          A panel lists the judgments this one cites and those in the collection that cite it, found from Supreme
          Court Reports citations in the court&apos;s text. AIR, SCC and Cri LJ citations are listed as outside the
          collection.
        </p>
      </section>

      <section className="how-section" aria-labelledby="sections-title" id="sections" tabIndex={-1}>
        <h2 id="sections-title">Checking sections in a document</h2>
        <p>
          Paste a charge sheet or FIR and every IPC or BNS section reference is listed with its mapping, any number
          that means something else in the other code, and legal-status notes. A section with no code stated shows
          both meanings. No AI is used.
        </p>
      </section>

      <section className="how-section" aria-labelledby="research-title" id="research" tabIndex={-1}>
        <h2 id="research-title">My research</h2>
        <p>
          Save judgments, paragraphs (with pinpoint) and mappings into folders with notes, then export a memo. Only
          references are stored; the text is read from the collection when you open or export.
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
        <p>
          Built with FastAPI, React, SQLite; answers by an AI model through OpenRouter or Gemini. Judgments:{" "}
          {CORPUS.source}.
        </p>
        <p>{EVAL_FOOTNOTE}</p>
      </footer>
    </article>
  );
}
