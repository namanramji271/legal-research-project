import { APP_NAME } from "../brand.js";
import { CONSISTENCY, CORPUS, EVAL_FOOTNOTE, QA_CHECK, SEARCH_EVAL } from "../evidence.js";
import { CitationChecker, ConsistencyDots, MeasuredPopover } from "../landing/Evidence.jsx";
import LandingRedline from "../landing/LandingRedline.jsx";
import SectionBox from "../landing/SectionBox.jsx";
import TracingHero from "../landing/TracingHero.jsx";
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
              // A4: one Sign in here; "Create account" and "Sign in" follow in the hero, so keyboard
              // users don't tab through the same pair twice in a row.
              <button type="button" className="lp-btn lp-btn-quiet" onClick={onSignIn}>
                Sign in
              </button>
            )}
          </nav>
        </header>

        <main>
          <section className="lp-wrap lp-hero" aria-labelledby="lp-hero-title">
            <h1 id="lp-hero-title">The number changed. Most of the precedent didn’t.</h1>
            <p className="lp-sub">
              {APP_NAME} searches Supreme Court judgments on murder, culpable homicide and private defence. It turns BNS
              section numbers into the IPC numbers those judgments use, and checks that every case an answer cites was among
              the judgments used.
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
                id="lp-redline-title"
                cite="IPC 304 → BNS 105"
                gloss="Punishment for culpable homicide not amounting to murder"
                title="Same offence. New words."
                lede="Culpable homicide kept its shape when it moved to the BNS, but not its words: a five-year minimum appears where the IPC had none. These are the official texts, compared word by word."
              >
                <LandingRedline detail={data.detail304} />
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
                        numbers. A question counts when both return the same top 5 judgments (keyword search).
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
            {CORPUS.scopeShort} Questions outside that collection are usually declined rather than answered from memory. Search ranks by keyword match, which did at least as well as the other method
            tested on {SEARCH_EVAL.questions} hand-judged questions.
          </p>
          <Actions onSignIn={onSignIn} onSignUp={onSignUp} signedIn={signedIn} />
          <p className="lp-foot">
            Judgments from {CORPUS.source} ({CORPUS.passages} passages). Official IPC and BNS texts from India
            Code. {EVAL_FOOTNOTE}
          </p>
        </div>
      </footer>
    </div>
  );
}
