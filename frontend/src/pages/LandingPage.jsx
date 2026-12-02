import { APP_NAME } from "../brand.js";
import { CONSISTENCY, CORPUS, EVAL_FOOTNOTE, QA_CHECK, SEARCH_EVAL } from "../evidence.js";
import { CitationChecker, ConsistencyDots, MeasuredPopover } from "../landing/Evidence.jsx";
import FeatureCards from "../landing/FeatureCards.jsx";
import Lens from "../landing/Lens.jsx";
import SectionBox from "../landing/SectionBox.jsx";
import TracingHero from "../landing/TracingHero.jsx";
import TranslationSlider from "../landing/TranslationSlider.jsx";
import useLandingData from "../landing/useLandingData.js";
import "../landing/landing.css";

function Actions({ onSignIn, onSignUp, signedIn }) {
  if (signedIn) {
    return (
      <div className="lp-cta">
        <button type="button" className="lp-btn" onClick={signedIn.onBack}>
          {signedIn.label}
        </button>
      </div>
    );
  }
  return (
    <div className="lp-cta">
      <button type="button" className="lp-btn" onClick={onSignUp}>
        Create account
      </button>
      <button type="button" className="lp-btn lp-btn-quiet" onClick={onSignIn}>
        Sign in
      </button>
    </div>
  );
}

/** A content section with its marginal note (L7): the note cites, it never labels; hidden below 880px. */
function Row({ id, cite, gloss, title, lede, children }) {
  return (
    <section className="lp-section lp-row" aria-labelledby={id}>
      <p className="lp-margin">
        <strong>{cite}</strong>
        {gloss}
      </p>
      <div>
        <h2 id={id}>{title}</h2>
        {lede && <p className="lp-lede">{lede}</p>}
        {children}
      </div>
    </section>
  );
}

/**
 * The public landing page (shape-plan 4.5; preview D `landing.html`; inventory L1-L15). Logged-out
 * visitors see it first. Every number and text is real project data: the mapping table and official
 * texts (/mapping/all, /mapping/detail), the fixed showcase (/landing/showcase) and the recorded
 * evaluation numbers (evidence.js). Nothing here needs an account.
 */
export default function LandingPage({ onSignIn, onSignUp, onOpenSection, signedIn = null }) {
  const data = useLandingData();

  return (
    <div className="lp">
      <div className="lp-field">
        <header className="lp-wrap lp-top">
          <a
            className="lp-wordmark"
            href="#top"
            onClick={(event) => {
              event.preventDefault();
              window.scrollTo({ top: 0 });
            }}
          >
            {APP_NAME}
          </a>
          <nav className="lp-top-actions" aria-label="Account">
            {signedIn ? (
              <button type="button" className="lp-btn" onClick={signedIn.onBack}>
                {signedIn.label}
              </button>
            ) : (
              <>
                <button type="button" className="lp-btn lp-btn-quiet" onClick={onSignIn}>
                  Sign in
                </button>
                <button type="button" className="lp-btn lp-btn-create" onClick={onSignUp}>
                  Create account
                </button>
              </>
            )}
          </nav>
        </header>

        <main>
          <section className="lp-wrap lp-hero" aria-labelledby="lp-hero-title">
            <h1 id="lp-hero-title">The number changed. The precedent didn’t.</h1>
            <p className="lp-sub">
              {APP_NAME} searches Supreme Court judgments on murder, culpable homicide and private defence. It turns BNS
              section numbers into the IPC numbers those judgments use, and checks every case an answer cites.
            </p>
            <Actions onSignIn={onSignIn} onSignUp={onSignUp} signedIn={signedIn} />
            <TracingHero mapping={data.mapping} detail={data.detail302} />
            <SectionBox
              mapping={data.mapping}
              onOpenSection={onOpenSection}
              onRetry={() => data.reload(["mapping"])}
              signedIn={Boolean(signedIn)}
            />
          </section>

          <div className="lp-paper">
            <div className="lp-wrap">
              <Row
                id="lp-lens-title"
                cite="IPC 304 → BNS 105"
                gloss="Punishment for culpable homicide not amounting to murder"
                title="Same offence. New words."
                lede="Move the lens over IPC 304 to read BNS 105 inside it. Culpable homicide kept its shape when it moved to the BNS, but not its words: a five-year minimum appears where the IPC had none."
              >
                <Lens detail={data.detail304} />
              </Row>

              <Row
                id="lp-ts-title"
                cite="Section 103"
                gloss="BNS: punishment for murder. IPC: private defence of property."
                title="BNS 103 is murder. IPC 103 is not."
                lede="The judgments were written under the IPC, where 103 is private defence of property. Search “Section 103 BNS” as written and the number finds the wrong law. Drag the divider to compare."
              >
                <TranslationSlider showcase={data.showcase} />
              </Row>

              <Row
                id="lp-feat-title"
                cite={`${CORPUS.judgments} judgments`}
                gloss={`${CORPUS.court} of India, decided before the BNS`}
                title="Four tools, one collection."
              >
                <FeatureCards showcase={data.showcase} mapping={data.mapping} />
              </Row>

              <Row
                id="lp-ev-title"
                cite={`${CONSISTENCY.total} + ${QA_CHECK.questions} questions`}
                gloss="translation consistency, and QA check v2"
                title="Tested on real questions, with the limits stated."
              >
                <div className="lp-ev">
                  <div className="lp-card">
                    <h3>Translation keeps results consistent</h3>
                    <p>The same {CONSISTENCY.total} questions, asked with BNS numbers and with IPC numbers.</p>
                    <ConsistencyDots />
                    <p className="lp-caveat">
                      The other {CONSISTENCY.total - CONSISTENCY.withTranslation} still differ: translation makes
                      results consistent more often, not always.
                    </p>
                    <MeasuredPopover title="Translation consistency">
                      <p>
                        {CONSISTENCY.total} questions were asked twice, once with BNS section numbers and once with IPC
                        numbers. A question counts when both return the same top 5 judgments (BM25 + stopwords).
                      </p>
                      <p>
                        <strong>
                          {CONSISTENCY.withoutTranslation} of {CONSISTENCY.total}
                        </strong>{" "}
                        without translation,{" "}
                        <strong>
                          {CONSISTENCY.withTranslation} of {CONSISTENCY.total}
                        </strong>{" "}
                        with it.
                      </p>
                    </MeasuredPopover>
                  </div>
                  <div className="lp-card">
                    <h3>The citation checker, on and off</h3>
                    <CitationChecker showcase={data.showcase} />
                    <MeasuredPopover title="QA check v2">
                      <p>
                        {QA_CHECK.questions} questions through the production answer path:{" "}
                        {QA_CHECK.categories.map((c) => `${c.count} ${c.label}`).join(", ")}.
                      </p>
                      <p>
                        <strong>{QA_CHECK.fabricatedCitations} fabricated citations</strong>;{" "}
                        {QA_CHECK.passedStrict} of {QA_CHECK.questions} passed the strict rule, and{" "}
                        {QA_CHECK.trapsPassedStrict} of {QA_CHECK.traps} trap questions were declined ({QA_CHECK.model}).
                      </p>
                      <p>
                        <strong>Caveat:</strong> the out-of-scope rule was relaxed after the first run; under the
                        original rule {QA_CHECK.outOfScopeStrict} of 5 out-of-scope questions pass.
                      </p>
                    </MeasuredPopover>
                  </div>
                </div>
              </Row>
            </div>
          </div>
        </main>
      </div>

      <footer className="lp-field lp-close">
        <div className="lp-wrap lp-close-inner">
          <h2>Built for one corner of criminal law, and honest about it.</h2>
          <p>
            {CORPUS.judgments} {CORPUS.court} judgments on murder, culpable homicide and private defence (
            {CORPUS.sections}), all decided before the BNS. Questions outside that collection are declined, not
            answered from memory. Search ranks by keywords (BM25), which scored {SEARCH_EVAL.metric}{" "}
            {SEARCH_EVAL.bm25} on {SEARCH_EVAL.questions} hand-judged questions.
          </p>
          <Actions onSignIn={onSignIn} onSignUp={onSignUp} signedIn={signedIn} />
          <p className="lp-foot">
            Judgments from {CORPUS.sourceDatasets} ({CORPUS.passages} passages). Official IPC and BNS texts from India
            Code. {EVAL_FOOTNOTE}
          </p>
        </div>
      </footer>
    </div>
  );
}
