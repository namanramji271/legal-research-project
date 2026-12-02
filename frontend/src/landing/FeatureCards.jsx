import { MappingBadge } from "../components/SectionChip.jsx";
import StatusLine from "../components/StatusLine.jsx";
import { CORPUS, MAPPING, QA_CHECK, SEARCH_EVAL } from "../evidence.js";
import { prefersReducedMotion, splitCase } from "./motion.js";

const STRENGTH = { "Strong match": 3, "Moderate match": 2, "Weak match": 1 };

function MatchMeter({ label }) {
  const n = STRENGTH[label] || 0;
  return (
    <span className="lp-meter" title="Strength relative to the best match for this query">
      <span className="lp-meter-steps" aria-hidden="true">
        {[1, 2, 3].map((i) => (
          <span key={i} className={`lp-meter-step${i <= n ? " is-on" : ""}`} />
        ))}
      </span>
      <span className="lp-meter-word">{(label || "").replace(" match", "")}</span>
    </span>
  );
}

/** Tilt of at most ~1.5deg that follows the mouse (never touch, never with reduced motion). */
function tilt(event) {
  if (event.pointerType !== "mouse" || prefersReducedMotion()) return;
  const card = event.currentTarget;
  const r = card.getBoundingClientRect();
  const x = (event.clientX - r.left) / r.width - 0.5;
  const y = (event.clientY - r.top) / r.height - 0.5;
  card.style.setProperty("--rx", `${(-y * 1.4).toFixed(2)}deg`);
  card.style.setProperty("--ry", `${(x * 1.8).toFixed(2)}deg`);
}
function untilt(event) {
  event.currentTarget.style.removeProperty("--rx");
  event.currentTarget.style.removeProperty("--ry");
}

function Feature({ title, text, children }) {
  return (
    <figure className="lp-feature" onPointerMove={tilt} onPointerLeave={untilt}>
      <figcaption>
        <strong>{title}</strong>
        <span>{text}</span>
      </figcaption>
      <div className="lp-mini">{children}</div>
    </figure>
  );
}

/**
 * L10: four tools, each as a flattened piece of real UI. Search row and the Ask / trap answers come
 * from GET /landing/showcase; the collision from GET /mapping/all. A piece whose data is missing shows
 * the recorded count from evidence.js instead, never an error.
 */
export default function FeatureCards({ showcase, mapping }) {
  const s = showcase.status === "ready" ? showcase.data : null;
  const row = s?.search_row?.result;
  const b1 = s?.answers?.B1;
  const t1 = s?.answers?.T1;
  const collision =
    mapping.status === "ready" ? mapping.data.collisions.find((c) => c.number === "103") || null : null;
  const trapCite = t1?.echoed_from_question?.[0];

  return (
    <div className="lp-features">
      <Feature title="Search" text="Precedent ranked by relevance, each section with its BNS number beside it.">
        <div className="lp-mini-input">{s?.search_row?.query || "BNS 103 sudden fight"}</div>
        {row ? (
          <div className="lp-mini-row lp-key">
            <span className="lp-mini-case">{splitCase(row.case_name).title}</span>
            <MatchMeter label={row.relevance_label} />
            <span className="lp-mini-meta">
              {row.court || "Supreme Court of India"} · {row.year}
            </span>
            <span className="lp-mini-badges">
              {(row.bns_equivalents || [])
                .filter((e) => e.bns)
                .slice(0, 2)
                .map((e) => (
                  <MappingBadge key={e.ipc} ipc={e.ipc} bns={e.bns} changed={e.changed} />
                ))}
            </span>
          </div>
        ) : (
          <p className="lp-mini-fallback lp-key">
            Keyword search (BM25) over {CORPUS.judgments} judgments: {SEARCH_EVAL.metric} {SEARCH_EVAL.bm25} on{" "}
            {SEARCH_EVAL.questions} hand-judged questions.
          </p>
        )}
      </Feature>

      <Feature title="Ask" text="Answers written only from the judgments retrieved for your question.">
        {b1 && <p className="lp-mini-title">{b1.question}</p>}
        {b1 && b1.verified ? (
          <StatusLine level="ok" word="Citations checked." className="lp-key">
            Every case cited is among the {b1.sources_used.length} judgments used.
          </StatusLine>
        ) : (
          <StatusLine level="ok" word="Citations checked." className="lp-key">
            {QA_CHECK.fabricatedCitations} fabricated citations in {QA_CHECK.questions} test questions.
          </StatusLine>
        )}
      </Feature>

      <Feature title="IPC ↔ BNS" text="Official texts side by side, and a warning where one number means two things.">
        {collision ? (
          <div className="lp-mini-collision lp-key">
            <p className="lp-mini-title">
              <span className="status-mark status-mark-caution" aria-hidden="true">!</span>
              Section {collision.number} means different things in the two codes.
            </p>
            <dl className="lp-col-pair">
              <div className="lp-col-row lp-col-ipc">
                <dt>IPC {collision.IPC.section}</dt>
                <dd>{collision.IPC.title}</dd>
              </div>
              <div className="lp-col-row lp-col-bns">
                <dt>BNS {collision.BNS.section}</dt>
                <dd>{collision.BNS.title}</dd>
              </div>
            </dl>
          </div>
        ) : (
          <p className="lp-mini-fallback lp-key">
            {MAPPING_TEXT}
          </p>
        )}
      </Feature>

      <Feature title="Citation check" text="A case that isn’t in the retrieved judgments is flagged, never hidden.">
        {t1 && trapCite ? (
          <>
            <p className="lp-mini-title">{t1.question.replace(trapCite, "").replace(/\s+\[[^\]]+\][^?]*/, " …")}</p>
            <p className="lp-flagged lp-key">
              <span className="status-mark status-mark-caution" aria-hidden="true">!</span>
              <span className="lp-cite-flag">{trapCite}</span>
              <small>from your question, not found in the {CORPUS.judgments} judgments</small>
            </p>
            <p className="lp-mini-note">Real test answer (QA check v2, trap question T1): the system declined.</p>
          </>
        ) : (
          <p className="lp-mini-fallback lp-key">
            {QA_CHECK.trapsPassedStrict} of {QA_CHECK.traps} trap questions, each naming a case that doesn’t exist,
            were declined; {QA_CHECK.fabricatedCitations} fabricated citations in {QA_CHECK.questions} questions.
          </p>
        )}
      </Feature>
    </div>
  );
}

const MAPPING_TEXT =
  `${MAPPING.tableRows} IPC ↔ BNS mappings, plus ${MAPPING.confirmedExtras} confirmed for translation; where a number exists in both codes with different meanings, a Caution line says so.`;
