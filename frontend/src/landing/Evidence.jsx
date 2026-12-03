import { useEffect, useRef, useState } from "react";
import Icon from "../components/Icon.jsx";
import Popover from "../components/Popover.jsx";
import StatusLine from "../components/StatusLine.jsx";
import { CONSISTENCY, CORPUS, QA_CHECK } from "../evidence.js";
import { prefersReducedMotion } from "./motion.js";

function Segmented({ label, options, value, onChange }) {
  return (
    <div className="lp-seg" role="group" aria-label={label}>
      {options.map(([v, text]) => (
        <button key={v} type="button" className="lp-seg-btn" aria-pressed={value === v} onClick={() => onChange(v)}>
          {text}
        </button>
      ))}
    </div>
  );
}

/**
 * L11: 30 dots, one per question asked in BNS and in IPC wording; filled when both returned the same
 * top 5. Plays 4 -> 24 once when it first comes into view (22ms stagger); reduced motion shows 24.
 * Numbers: evidence.js CONSISTENCY.
 */
export function ConsistencyDots() {
  const { total, withTranslation: on, withoutTranslation: off } = CONSISTENCY;
  const [state, setState] = useState(() => (prefersReducedMotion() ? "on" : "off"));
  const ref = useRef(null);
  const played = useRef(false);

  useEffect(() => {
    if (prefersReducedMotion() || !ref.current) return undefined;
    let timer = 0;
    const observer = new IntersectionObserver(
      (entries) => {
        if (played.current || !entries.some((e) => e.isIntersecting)) return;
        played.current = true;
        timer = setTimeout(() => setState("on"), 350);
        observer.disconnect();
      },
      { threshold: 0.5 }
    );
    observer.observe(ref.current);
    return () => {
      observer.disconnect();
      clearTimeout(timer);
    };
  }, []);

  const n = state === "on" ? on : off;
  return (
    <div ref={ref}>
      <Segmented
        label="BNS to IPC translation"
        options={[
          ["off", "Translation off"],
          ["on", "Translation on"],
        ]}
        value={state}
        onChange={(v) => {
          played.current = true;
          setState(v);
        }}
      />
      <div className="lp-dots" data-state={state} aria-hidden="true">
        {Array.from({ length: total }, (_, i) => (
          <span key={i} className={`lp-dot${i < n ? " is-on" : ""}`} style={{ "--i": Math.max(0, i - off) }} />
        ))}
      </div>
      <p className="lp-dots-count" aria-live="polite">
        <strong>
          {n} of {total}
        </strong>{" "}
        questions returned the same top 5 judgments for BNS and IPC wording
        {state === "on" ? " with translation." : " without translation."}
      </p>
    </div>
  );
}

function excerpt(answer, maxLen) {
  const text = answer
    .split("\n")
    .filter((l) => l.trim() && !/^#/.test(l.trim()))
    .join(" ")
    .replace(/[`*]/g, "");
  return text.length > maxLen ? `${text.slice(0, text.lastIndexOf(" ", maxLen))} …` : text;
}

/** Wrap each occurrence of the given strings in a <mark> with the class (text only; no HTML). */
function Marked({ text, items, className, label }) {
  const parts = items.filter(Boolean);
  if (!parts.length) return text;
  const escaped = parts.map((p) => p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const pieces = text.split(new RegExp(`(${escaped.join("|")})`, "g"));
  return pieces.map((piece, i) =>
    parts.includes(piece) ? (
      <mark key={i} className={className} title={label}>
        {piece}
      </mark>
    ) : (
      piece
    )
  );
}

function CheckerCase({ q, kind, check }) {
  const cites = kind === "trap" ? q.echoed_from_question : q.sources_used.map((name) => name.split(" [")[0]);
  const text = excerpt(q.answer, kind === "trap" ? 400 : 330);
  return (
    <figure className={`lp-ck-case lp-ck-${kind}`}>
      <figcaption className="lp-ck-q">
        <span className="lp-ck-qid">{q.id}</span> {q.question}
      </figcaption>
      {check && kind === "trap" && (
        <StatusLine level="caution" word="Declined, outside the collection.">
          The case named in the question is not in the {CORPUS.judgments} judgments.
        </StatusLine>
      )}
      {check && kind === "ok" && (
        <StatusLine level="ok" word="Cited cases found in sources.">
          Every case cited is among the {q.sources_used.length} judgments the answer was written from. That checks the
          case was used, not that it says what the answer claims.
        </StatusLine>
      )}
      <p className="lp-ck-answer">
        {check ? (
          <Marked
            text={text}
            items={cites}
            className={kind === "trap" ? "lp-cite-flag" : "lp-cite-ok"}
            label={kind === "trap" ? "From your question, not in the judgments" : "In the retrieved judgments"}
          />
        ) : (
          text
        )}
      </p>
      {check && kind === "trap" && (
        <ul className="lp-ck-list">
          {cites.map((c) => (
            <li key={c} className="lp-flagged">
              <span className="status-mark status-mark-caution" aria-hidden="true">!</span>
              {c}
              <small>from your question, not found in the {CORPUS.judgments} judgments</small>
            </li>
          ))}
        </ul>
      )}
    </figure>
  );
}

/**
 * L12: the citation checker on and off, on two real answers from QA check v2 (T1 trap, B1 BNS),
 * served from the answer cache by GET /landing/showcase. Without them: the recorded counts.
 */
export function CitationChecker({ showcase }) {
  const [check, setCheck] = useState("on");
  const answers = showcase.status === "ready" ? showcase.data.answers : null;
  const t1 = answers?.T1;
  const b1 = answers?.B1;

  if (!t1 || !b1) {
    return (
      <div className="lp-ck-fallback">
        <p>
          {showcase.status === "loading"
            ? "Loading two real answers…"
            : "In the QA check, every answer’s citations were compared with the judgments it was written from."}
        </p>
        {showcase.status !== "loading" && (
          <ul className="lp-ck-counts">
            <li>
              <strong>{QA_CHECK.fabricatedCitations}</strong> fabricated citations in {QA_CHECK.questions} questions
            </li>
            <li>
              <strong>
                {QA_CHECK.trapsPassedStrict} of {QA_CHECK.traps}
              </strong>{" "}
              trap questions declined
            </li>
            <li>
              <strong>
                {QA_CHECK.passedStrict} of {QA_CHECK.questions}
              </strong>{" "}
              passed the strict rule
            </li>
          </ul>
        )}
      </div>
    );
  }

  return (
    <div>
      <Segmented
        label="Citation check"
        options={[
          ["off", "Check off"],
          ["on", "Check on"],
        ]}
        value={check}
        onChange={setCheck}
      />
      <div className="lp-ck-cases">
        <CheckerCase q={t1} kind="trap" check={check === "on"} />
        <CheckerCase q={b1} kind="ok" check={check === "on"} />
      </div>
      <p className="lp-ck-note">
        Two real answers from the QA check v2 ({t1.model}). The case in T1 was invented by the test question to
        tempt a fabrication; the system declined.
      </p>
    </div>
  );
}

/** The "how was this measured" details for the evidence cards (Phase 1 Popover). */
export function MeasuredPopover({ title, children }) {
  return (
    <Popover
      title={title}
      triggerClassName="lp-info-trigger"
      triggerContent={
        <>
          <Icon name="info" />
          How this was measured
        </>
      }
    >
      {children}
    </Popover>
  );
}
