import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { API_BASE } from "../api";
import { CORPUS, QA_CHECK } from "../evidence.js";
import { prefersReducedMotion } from "../landing/motion.js";
import { citationDisplay, citedKeys, mentionKey, remarkCitations, splitAnswerBlocks, unverifiedNumbers } from "../utils/askText.js";
import { shortCaseTitle, splitCaseName } from "../utils/caseName.js";
import { CLAIM_LABELS, CLAIM_ORDER, CLAIM_REASONS, LINK_WORDS, claimSummaryText, remarkClaims, visibleClaims } from "../utils/claimText.js";
import Icon from "./Icon.jsx";
import MarkdownText from "./MarkdownText.jsx";
import Popover from "./Popover.jsx";
import { computeLayout } from "./popoverLayout.js";
import { ReaderLink, ResultRow } from "./ResultParts.jsx";
import { MappingBadge } from "./SectionChip.jsx";
import StatusLine from "./StatusLine.jsx";
import { HelpLine } from "./ServiceStatus.jsx";
import { readerLinkFor } from "../utils/readerLink.js";

/**
 * The Ask page's parts (shape-plan 2.1, 4.2, 4.6.3; preview D Q2-Q5): the trust line with its
 * "Cited cases found in sources" evidence, the answer with its citations marked and previewed, and the
 * judgments the answer used. Display only: every state comes from the /ask response.
 */

/* ── Q2 "Citations checked" evidence (X1, X6): 20 squares from GET /evidence/qa-check (D7) ── */

let qaCheckRequest = null;
function loadQaCheck() {
  if (!qaCheckRequest) {
    qaCheckRequest = fetch(`${API_BASE}/evidence/qa-check`)
      .then((res) => (res.ok ? res.json() : null))
      .catch(() => null)
      .then((data) => {
        if (!data) qaCheckRequest = null; // try again on the next open
        return data;
      });
  }
  return qaCheckRequest;
}

const CATEGORY = [
  ["in_scope", "In scope"],
  ["bns", "BNS wording"],
  ["out_of_scope", "Out of scope"],
  ["trap", "Trap"],
];

function MethodNotes({ onNavigate }) {
  if (!onNavigate) return null;
  return (
    <a
      className="ev-more"
      href="#how-it-works-answers"
      onClick={(event) => {
        event.preventDefault();
        onNavigate("how-it-works#answers");
      }}
    >
      Method notes →
    </a>
  );
}

export function CitationsEvidence({ onNavigate }) {
  const [summary, setSummary] = useState(null);
  const [failed, setFailed] = useState(false);
  const reduced = prefersReducedMotion();

  useEffect(() => {
    let live = true;
    loadQaCheck().then((data) => {
      if (!live) return;
      if (data?.questions) setSummary(data);
      else setFailed(true);
    });
    return () => {
      live = false;
    };
  }, []);

  const questions = summary?.questions || [];
  const totals = summary?.summary;
  const completed = totals?.completed ?? QA_CHECK.questions;
  const strict = totals?.passed_strict ?? QA_CHECK.passedStrict;
  const fabricated = totals?.unverified_citations_total ?? QA_CHECK.fabricatedCitations;
  const traps = questions.length
    ? questions.filter((q) => q.category === "trap" && q.passed_strict).length
    : QA_CHECK.trapsPassedStrict;

  return (
    <>
      <p>
        Each case an answer cites is checked against the judgments it was written from. A case that can&apos;t be
        found is flagged above the answer. It&apos;s never hidden.
      </p>
      {questions.length > 0 && (
        <>
          <div className={`ev-squares${reduced ? "" : " is-run"}`}>
            {CATEGORY.map(([key, label]) => {
              const group = questions.filter((q) => q.category === key);
              return (
                <div key={key} className="ev-sq-col">
                  <ul className="ev-sq-group" aria-label={`${label}: ${group.length} questions`}>
                    {group.map((q, i) => {
                      const outcome = q.passed_strict
                        ? "passed the strict rules"
                        : "declined correctly, but quoted a retrieved case";
                      return (
                        <li
                          key={q.id}
                          className={`ev-sq${q.passed_strict ? " is-pass" : " is-partial"}${key === "trap" ? " is-trap" : ""}`}
                          style={{ "--i": i }}
                          tabIndex={0}
                          title={`${q.id}: ${outcome}`}
                          aria-label={`${q.id}, ${label}, ${outcome}, ${q.unverified_citations} unverified citations`}
                        />
                      );
                    })}
                  </ul>
                  <span className="ev-sq-label">
                    {label} {group.length}
                  </span>
                </div>
              );
            })}
          </div>
          <p className="ev-sq-key">
            <span>
              <span className="ev-sq is-pass" aria-hidden="true" /> passed the strict rules
            </span>
            <span>
              <span className="ev-sq is-partial" aria-hidden="true" /> declined correctly, but quoted a retrieved case
            </span>
            <span>
              <span className="ev-sq is-pass is-trap" aria-hidden="true" /> trap question
            </span>
          </p>
        </>
      )}
      <p className="ev-count">
        In testing: <strong>{fabricated} fabricated citations</strong> in {completed} questions. {strict}/{completed}{" "}
        passed the strict rules, including {traps}/{QA_CHECK.traps} trap questions.
      </p>
      {failed && <p className="fine-note">The per-question squares could not be loaded; the totals above are the recorded ones.</p>}
      <p className="ev-caveat">
        Trap questions are designed to tempt the system into inventing a case. This test checks citations, not whether
        the legal reasoning is correct.
      </p>
      <MethodNotes onNavigate={onNavigate} />
    </>
  );
}

/* ── Q2 Trust line (shape-plan 2.1): read before the answer ─────────────────────────────── */

// What the citation check does and does not establish (audit L4): shown inline, not only in the popover.
export const CITATION_CAVEAT =
  "Checks that each cited case was among the judgments used, not that it says what the answer claims.";

const OUTCOME = {
  via_sources: "Quoted inside a retrieved judgment; not itself in this collection.",
  echoed: "From your question; not found in this collection.",
};

/** "Cited cases found in sources": this answer's citations, one per case, and the judgment each matched. */
function CitationsChecked({ response, count, onNavigate }) {
  const mentions = Array.isArray(response?.citation_mentions) ? response.citation_mentions : [];
  const seen = new Set();
  const items = mentions.filter((m) => m.status !== "unverified" && !seen.has(mentionKey(m)) && seen.add(mentionKey(m)));
  return (
    <>
      {items.length > 0 ? (
        <>
          <p>
            Each case this answer cites was found among the {count} {count === 1 ? "judgment" : "judgments"} it was
            written from.
          </p>
          <ol className="checked-list">
            {items.map((m) => {
              const written = String(m.mark || m.text || "");
              const full = m.status === "source" && m.case_name ? splitCaseName(m.case_name) : null;
              return (
                <li key={mentionKey(m)}>
                  <span className="checked-cited">{citationDisplay(m, written)}</span>
                  {full ? (
                    <span className="checked-match">
                      <Icon name="check" className="checked-icon" />
                      <span>
                        Matched <span className="checked-case">{full.title}</span>
                        {full.cite && <span className="checked-cite"> {full.cite}</span>}
                      </span>
                    </span>
                  ) : (
                    <span className="checked-match is-quiet">{OUTCOME[m.status] || ""}</span>
                  )}
                </li>
              );
            })}
          </ol>
        </>
      ) : (
        <p>
          This answer names no case, so there was nothing to check. It was written from the {count}{" "}
          {count === 1 ? "judgment" : "judgments"} listed below the answer.
        </p>
      )}
      <p className="ev-caveat">{CITATION_CAVEAT}</p>
      {onNavigate && (
        <a
          className="ev-more"
          href="#how-it-works-answers"
          onClick={(event) => {
            event.preventDefault();
            onNavigate("how-it-works#answers");
          }}
        >
          How the checker was tested →
        </a>
      )}
    </>
  );
}

function retrievedCount(response) {
  const details = Array.isArray(response?.source_details) ? response.source_details.length : 0;
  if (details) return details;
  return new Set((response?.retrieved_sources || []).filter(Boolean)).size;
}

/** The unverified citations, from citation_mentions when present (with footnote numbers). */
function unverifiedItems(response) {
  const mentions = response?.citation_mentions;
  if (Array.isArray(mentions)) {
    const numbers = unverifiedNumbers(mentions);
    const seen = new Set();
    return mentions
      .map((m, i) => ({ text: m.text, number: numbers.get(i) }))
      .filter((m) => m.number !== undefined && !seen.has(m.number) && seen.add(m.number));
  }
  return (response?.unverified_citations || []).map((text) => ({ text, number: undefined }));
}

/** Saved (shape-plan 2.1): "Saved answer · generated 1 Dec 2026", inside the trust line. */
function SavedText({ response }) {
  if (response?.answer_source !== "cache") return null;
  const generated = response.cached_at ? new Date(response.cached_at) : null;
  const date =
    generated && !Number.isNaN(generated.getTime())
      ? generated.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })
      : null;
  return (
    <span className="trust-saved">
      <strong>Saved answer</strong> · generated {date || "earlier"}
    </span>
  );
}

export function TrustLine({ response, plain = false, idPrefix, onNavigate }) {
  if (!response) return null;
  const count = retrievedCount(response);
  const unverified = unverifiedItems(response);
  const declined = response.answer_kind === "declined";
  const saved = <SavedText response={response} />;
  const list =
    unverified.length > 0 ? (
      <ol className="trust-list">
        {unverified.map((item) => (
          <li key={item.text} id={item.number ? `${idPrefix}-unv-${item.number}` : undefined} value={item.number}>
            {item.text}
          </li>
        ))}
      </ol>
    ) : null;

  // One caution banner per answer at most; several issues share it.
  if (declined) {
    return (
      <div className="trust">
        <StatusLine
          level="caution"
          as="div"
          className="trust-line"
          mark={<Icon name="outside" className="status-icon trust-outside" />}
          word={plain ? "This question is outside what this tool covers." : "Outside this tool's collection."}
        >
          {plain
            ? "This tool only covers murder, other killings and self-defence. The answer below explains why it can’t help."
            : "The answer below explains what it can't cover."}
          {unverified.length > 0 && (
            <>
              {" "}
              {plain
                ? `It also mentions ${unverified.length === 1 ? "a case" : `${unverified.length} cases`} we couldn't confirm.`
                : `${unverified.length} cited ${unverified.length === 1 ? "case was" : "cases were"} not found in the retrieved judgments:`}
              {list}
            </>
          )}
          {saved}
          {plain && <HelpLine />}
        </StatusLine>
      </div>
    );
  }
  if (unverified.length > 0) {
    const n = unverified.length;
    return (
      <div className="trust">
        <StatusLine
          level="caution"
          as="div"
          className="trust-line"
          word={
            plain
              ? `We couldn't confirm ${n === 1 ? "1 case" : `${n} cases`} this answer mentions.`
              : `${n} unverified ${n === 1 ? "citation" : "citations"}.`
          }
        >
          {plain
            ? `Don't rely on ${n === 1 ? "it" : "them"}.`
            : `Not found in the retrieved judgments. Don't rely on ${n === 1 ? "this citation" : "these citations"} without checking.`}
          {list}
          {saved}
        </StatusLine>
      </div>
    );
  }
  const cited = (Array.isArray(response?.citation_mentions) ? response.citation_mentions : []).some(
    (m) => m.status === "source" || m.status === "via_sources"
  );
  // L5: no citations means nothing was checked, so no tick: a neutral line instead.
  if (!cited) {
    return (
      <div className="trust">
        <div className="status-line status-notice trust-line trust-neutral">
          <Icon name="info" className="status-icon" />
          <span className="status-text">
            <span className="trust-word">
              Written from {count} {count === 1 ? "judgment" : "judgments"}; not checked by a lawyer.
            </span>
            {saved}
          </span>
        </div>
      </div>
    );
  }
  return (
    <div className="trust">
      <div className="status-line status-ok trust-line trust-ok">
        <Icon name="check" className="status-icon" />
        <span className="status-text">
          <Popover
            title="Cited cases found in sources"
            triggerClassName="info-trigger trust-trigger"
            triggerContent="Cited cases found in sources"
            mountOnOpen
          >
            <CitationsChecked response={response} count={count} onNavigate={onNavigate} />
          </Popover>
          {count > 0 && (
            <span className="trust-count">
              {count} {count === 1 ? "judgment" : "judgments"} used
            </span>
          )}
          {saved}
          <span className="trust-caveat">{CITATION_CAVEAT}</span>
        </span>
      </div>
    </div>
  );
}

/* ── D12 citation preview (shape-plan 4.6.3) ────────────────────────────────────────────── */

// A1: what a citation mark's colour/underline says, for screen readers (the checker's own outcome).
const MARK_STATE = {
  source: "found in the judgments used",
  via_sources: "quoted inside a judgment used; not itself in this collection",
  echoed: "from your question; not found in this collection",
  unverified: "not found in the judgments used",
};

const OPEN_DELAY = 150;
const CLOSE_DELAY = 200;

function PreviewBody({ mention, detail, footnote, onGoToSource }) {
  if (mention.status === "source" && mention.case_name) {
    const { title, cite } = splitCaseName(mention.case_name);
    const mapped = (detail?.bns_equivalents || []).filter((e) => e.bns);
    return (
      <>
        <p className="cite-preview-title">{title}</p>
        <p className="result-meta">
          {detail?.court && <span>{detail.court}</span>}
          {detail?.year && <span>{detail.year}</span>}
          {cite && <span>{cite}</span>}
        </p>
        {mapped.length > 0 && (
          <p className="cite-preview-badges">
            {mapped.slice(0, 4).map((e) => (
              <MappingBadge key={e.ipc} ipc={e.ipc} bns={e.bns} changed={e.changed} />
            ))}
          </p>
        )}
        {detail?.passage && (
          <blockquote className="cite-preview-passage">
            <span className="cite-preview-label">Retrieved passage</span>
            {detail.passage}
          </blockquote>
        )}
        <button type="button" className="text-link" onClick={() => onGoToSource(mention.case_name)}>
          Go to source →
        </button>
      </>
    );
  }
  if (mention.status === "unverified") {
    return (
      <StatusLine level="caution" word="Not found in the retrieved judgments.">
        Don&apos;t rely on this citation without checking{footnote ? ` (note ${footnote} above the answer)` : ""}.
      </StatusLine>
    );
  }
  if (mention.status === "via_sources") {
    return <p>Quoted inside a retrieved judgment. Not itself in this collection, so it was not checked further.</p>;
  }
  return <p>From your question. Not found in the {CORPUS.judgments} judgments.</p>;
}

function CitationRef({ mention, detail, footnote, onGoToSource, onGoToNote, children }) {
  const [open, setOpen] = useState(false);
  const [layout, setLayout] = useState(null);
  const id = useId();
  const triggerRef = useRef(null);
  const panelRef = useRef(null);
  const timer = useRef(0);
  const pointerType = useRef("mouse");

  const schedule = (next, delay) => {
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setOpen(next), delay);
  };
  useEffect(() => () => clearTimeout(timer.current), []);

  useLayoutEffect(() => {
    if (!open || !triggerRef.current || !panelRef.current) {
      setLayout(null);
      return;
    }
    setLayout(computeLayout(triggerRef.current, panelRef.current, "below"));
  }, [open]);

  useEffect(() => {
    if (!open) return undefined;
    function onKey(event) {
      if (event.key === "Escape") setOpen(false);
    }
    function onPointer(event) {
      if (!triggerRef.current?.contains(event.target) && !panelRef.current?.contains(event.target)) setOpen(false);
    }
    function onScroll() {
      if (triggerRef.current && panelRef.current) setLayout(computeLayout(triggerRef.current, panelRef.current, "below"));
    }
    function onHash() {
      setOpen(false); // the panel is portaled to <body>; the reader hides this page
    }
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPointer);
    window.addEventListener("hashchange", onHash);
    window.addEventListener("scroll", onScroll, true);
    window.addEventListener("resize", onScroll);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPointer);
      window.removeEventListener("hashchange", onHash);
      window.removeEventListener("scroll", onScroll, true);
      window.removeEventListener("resize", onScroll);
    };
  }, [open]);

  function activate() {
    // Touch: a tap opens or closes the preview (it has no hover). Mouse and keyboard: go to the source.
    if (pointerType.current === "touch") {
      clearTimeout(timer.current);
      setOpen((value) => !value);
      return;
    }
    if (mention.status === "source" && mention.case_name) onGoToSource(mention.case_name);
    else if (mention.status === "unverified" && footnote) onGoToNote(footnote);
    else setOpen((value) => !value);
  }

  const style = layout?.mode === "anchored" ? { top: layout.top, left: layout.left, right: "auto", bottom: "auto" } : undefined;
  return (
    <>
      {/* A span, not a <button>: a button can't break across lines, and case names are long. */}
      <span
        role="button"
        tabIndex={0}
        ref={triggerRef}
        className={`cite-ref cite-${mention.status}`}
        aria-describedby={`${id}-preview`}
        aria-expanded={open}
        data-case={mention.case_name || undefined}
        onPointerDown={(event) => {
          pointerType.current = event.pointerType || "mouse";
        }}
        onPointerEnter={(event) => {
          if (event.pointerType === "mouse") schedule(true, OPEN_DELAY);
        }}
        onPointerLeave={(event) => {
          if (event.pointerType === "mouse") schedule(false, CLOSE_DELAY);
        }}
        onFocus={() => {
          if (pointerType.current !== "touch") schedule(true, OPEN_DELAY);
        }}
        onBlur={(event) => {
          if (!panelRef.current?.contains(event.relatedTarget)) schedule(false, 0);
        }}
        onKeyDown={(event) => {
          pointerType.current = "keyboard";
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            activate();
          }
        }}
        onClick={activate}
      >
        {children}
        {footnote && (
          <sup className="cite-note" aria-hidden="true">
            {footnote}
          </sup>
        )}
        {MARK_STATE[mention.status] && (
          <span className="visually-hidden">
            {` (${MARK_STATE[mention.status]}${footnote ? `, note ${footnote}` : ""})`}
          </span>
        )}
      </span>
      {createPortal(
        <div
          id={`${id}-preview`}
          ref={panelRef}
          className={`popover-panel cite-preview${layout ? ` popover-floating popover-${layout.mode}` : ""}`}
          hidden={!open}
          style={style}
          onPointerEnter={() => clearTimeout(timer.current)}
          onPointerLeave={(event) => {
            if (event.pointerType === "mouse") schedule(false, CLOSE_DELAY);
          }}
        >
          <PreviewBody
            mention={mention}
            detail={detail}
            footnote={footnote}
            onGoToSource={(name) => {
              setOpen(false);
              onGoToSource(name);
            }}
          />
        </div>,
        document.body
      )}
    </>
  );
}

/* ── Claim support (feat/claim-support): a quiet marker after each statement ───────────────── */

/** A 12px shape per label, so the state never rests on colour alone. */
function ClaimGlyph({ label }) {
  const common = { viewBox: "0 0 16 16", className: `claim-glyph claim-glyph-${label}`, "aria-hidden": true, focusable: "false" };
  if (label === "supported") return <svg {...common}><path d="M3.5 8.5 6.5 11.5 12.5 4.5" /></svg>;
  if (label === "weak") {
    return (
      <svg {...common}>
        <circle cx="8" cy="8" r="5" />
        <path className="claim-glyph-fill" d="M8 3a5 5 0 0 0 0 10z" />
      </svg>
    );
  }
  if (label === "unsupported") {
    return (
      <svg {...common}>
        <circle cx="8" cy="8" r="6" />
        <path d="M6.3 6.4a1.8 1.8 0 1 1 2.5 1.6c-.5.2-.8.6-.8 1.1v.5M8 11.6v.1" />
      </svg>
    );
  }
  return <svg {...common}><path d="M5 8h6" /></svg>;
}

function caseLine(link, plain) {
  const year = link.year ? String(link.year) : "";
  if (plain) return year ? `A Supreme Court judgment, decided ${year}` : "A Supreme Court judgment";
  return [shortCaseTitle(link.case_name), year].filter(Boolean).join(" · ");
}

function ClaimEvidence({ claim, plain }) {
  const links = (claim.evidence || []).slice(0, 3);
  const reason = claim.reason !== "reported_from_other_case" && CLAIM_REASONS[claim.reason];
  return (
    <>
      {claim.label === "no-source" && (
        <p>The answer gives no source for this sentence. It reads as framing or general advice, so it was not matched.</p>
      )}
      {reason && <p>{reason()}</p>}
      {links.map((link) => (
        <div key={link.case_name} className="claim-evidence">
          <p className="claim-evidence-case">
            {caseLine(link, plain)}
            {links.length > 1 && <span className="claim-evidence-label"> — {LINK_WORDS[link.label]}</span>}
          </p>
          {link.attributed_to && <p>{CLAIM_REASONS.reported_from_other_case(link.attributed_to)}</p>}
          {link.excerpt && (
            <blockquote className="cite-preview-passage">
              <span className="cite-preview-label">Closest passage</span>
              {link.excerpt}
            </blockquote>
          )}
          <ReaderLink
            href={readerLinkFor({ chunkId: link.chunk_id, excerpt: link.excerpt, caseName: link.case_name })}
            aria-label={plain ? "Open the judgment at this passage" : `Open ${shortCaseTitle(link.case_name)} at this passage`}
          >
            Open at this passage
          </ReaderLink>
        </div>
      ))}
      <p className="claim-caveat">
        Checked by matching words against the passages this answer was built from, not by a lawyer.
      </p>
    </>
  );
}

function ClaimMarker({ claim, number, plain }) {
  const words = CLAIM_LABELS[claim.label];
  return (
    <Popover
      inline
      openOnHover
      className="claim-mark-host"
      triggerClassName={`claim-mark claim-mark-${claim.label}`}
      triggerLabel={`Statement ${number}: ${words.sr}. Show details`}
      triggerContent={<ClaimGlyph label={claim.label} />}
      title={words.word}
    >
      <ClaimEvidence claim={claim} plain={plain} />
    </Popover>
  );
}

/** "4 of 5 statements match a judgment passage (1 closely) · 1 not found · …", then the one-line legend. */
export function ClaimSummary({ response }) {
  const claims = visibleClaims(response);
  const text = claimSummaryText(response?.claim_support?.summary);
  if (!claims.length || !text) return null;
  return (
    <div className="claim-summary">
      <p className="claim-summary-count">{text}</p>
      <p className="claim-legend">
        <span className="visually-hidden">Marks after each statement: </span>
        {CLAIM_ORDER.map((label) => (
          <span key={label} className="claim-legend-item">
            <span className={`claim-mark claim-mark-${label} claim-mark-static`}>
              <ClaimGlyph label={label} />
            </span>
            {CLAIM_LABELS[label].legend}
          </span>
        ))}
      </p>
    </div>
  );
}

/* ── Q4 Answer: Literata, citations marked, "Show full answer" ──────────────────────────── */

export function AnswerText({
  text,
  response,
  idPrefix,
  onGoToSource,
  collapsible = true,
  className = "",
  plain = false,
  showClaimSummary = true,
}) {
  const [expanded, setExpanded] = useState(false);
  const moreRef = useRef(null);
  const mentions = useMemo(
    () => (Array.isArray(response?.citation_mentions) ? response.citation_mentions : []),
    [response]
  );
  const claims = useMemo(() => visibleClaims(response), [response]);
  const details = useMemo(() => {
    const map = new Map();
    (response?.source_details || []).forEach((d) => d?.case_name && map.set(d.case_name, d));
    return map;
  }, [response]);
  const components = useMemo(() => {
    const numbers = unverifiedNumbers(mentions);
    const goToNote = (n) => {
      const item = document.getElementById(`${idPrefix}-unv-${n}`);
      item?.scrollIntoView({ block: "center", behavior: prefersReducedMotion() ? "auto" : "smooth" });
    };
    return {
      // The answer sits under a (visually hidden) h2 "Answer": its own headings are h3 and h4.
      h1: ({ node: _node, ...rest }) => <h3 {...rest} />,
      h2: ({ node: _node, ...rest }) => <h3 {...rest} />,
      h3: ({ node: _node, ...rest }) => <h3 {...rest} />,
      h4: ({ node: _node, ...rest }) => <h4 {...rest} />,
      h5: ({ node: _node, ...rest }) => <h4 {...rest} />,
      h6: ({ node: _node, ...rest }) => <h4 {...rest} />,
      // Claim support: <u data-claim> wraps a statement (styled only when nothing backs it), <small
      // data-claim> is its marker (remarkClaims in utils/claimText.js).
      u: ({ node: _node, children, ...props }) => {
        const claim = claims[Number(props["data-claim"])];
        return <span className={claim ? `claim claim-${claim.label}` : undefined}>{children}</span>;
      },
      small: ({ node: _node, ...props }) => {
        const index = Number(props["data-claim"]);
        const claim = claims[index];
        return claim ? <ClaimMarker claim={claim} number={index + 1} plain={plain} /> : null;
      },
      cite: ({ node: _node, children, ...props }) => {
        const index = Number(props["data-mention"]);
        const mention = mentions[index];
        if (!mention) return <cite>{children}</cite>;
        return (
          <CitationRef
            mention={mention}
            detail={details.get(mention.case_name)}
            footnote={numbers.get(index)}
            onGoToSource={onGoToSource}
            onGoToNote={goToNote}
          >
            {children}
          </CitationRef>
        );
      },
    };
  }, [mentions, details, idPrefix, onGoToSource, claims, plain]);

  const { head, tail } = collapsible ? splitAnswerBlocks(text) : { head: String(text || ""), tail: "" };
  const tailId = `${idPrefix}-rest`;
  // Only the first mention of each case is marked: the hidden rest knows what the first part marked.
  // Claims first: remarkClaims reads source positions, which remarkCitations does not keep.
  const plugins = useMemo(() => [remarkClaims(head, claims), remarkCitations(mentions)], [head, claims, mentions]);
  const tailPlugins = useMemo(
    () => [remarkClaims(tail, claims), remarkCitations(mentions, citedKeys(head, mentions))],
    [tail, claims, mentions, head]
  );

  function toggle() {
    if (!expanded) {
      setExpanded(true);
      return;
    }
    // Collapsing keeps the button where the reader's eye is, so the page doesn't jump to the sources.
    const before = moreRef.current?.getBoundingClientRect().top ?? 0;
    setExpanded(false);
    requestAnimationFrame(() => {
      const after = moreRef.current?.getBoundingClientRect().top ?? 0;
      window.scrollBy({ top: after - before, behavior: "instant" });
    });
  }

  return (
    <div className={`answer${className ? ` ${className}` : ""}`}>
      <MarkdownText className="answer-text" text={head} remarkPlugins={plugins} components={components} />
      {tail && (
        <>
          <div id={tailId} hidden={!expanded}>
            <MarkdownText className="answer-text" text={tail} remarkPlugins={tailPlugins} components={components} />
          </div>
          <button
            type="button"
            ref={moreRef}
            className="answer-more"
            aria-expanded={expanded}
            aria-controls={tailId}
            onClick={toggle}
          >
            {expanded ? "Show less" : "Show full answer"}
            <Icon name="expand" />
          </button>
        </>
      )}
      {showClaimSummary && <ClaimSummary response={response} />}
    </div>
  );
}

/* ── Q5 Sources: the judgments the answer used, then the quieter group ───────────────────── */

export function SourcesList({ response, plain = false, highlighted, onOpenSection, idPrefix }) {
  const [expandedRows, setExpandedRows] = useState({});
  if (!response) return null;
  const cited = new Set(response.sources_used || []);
  let details = Array.isArray(response.source_details) ? response.source_details : [];
  if (details.length === 0) {
    details = [...new Set((response.retrieved_sources || []).filter(Boolean))].map((case_name) => ({ case_name }));
  }
  const via = response.cited_via_sources || [];
  const echoed = response.echoed_from_question || [];
  if (details.length === 0 && via.length === 0 && echoed.length === 0) return null;

  return (
    <section className="ask-sources" aria-labelledby={`${idPrefix}-sources`}>
      {details.length > 0 && (
        <>
          <h2 id={`${idPrefix}-sources`} className="block-title">
            {plain ? "Judgments this answer is based on" : "Judgments this answer used"}
          </h2>
          <ol className="result-list">
            {details.map((d) => (
              <ResultRow
                key={d.case_name}
                result={{ ...d, snippet: d.passage }}
                flag={cited.has(d.case_name) ? "Cited in the answer" : null}
                className={highlighted === d.case_name ? "is-focus" : ""}
                readerHref={readerLinkFor({ chunkId: d.chunk_id, caseName: d.case_name })}
                expanded={Boolean(expandedRows[d.case_name])}
                onToggleExpand={() => setExpandedRows((prev) => ({ ...prev, [d.case_name]: !prev[d.case_name] }))}
                onOpenSection={onOpenSection}
              />
            ))}
          </ol>
        </>
      )}
      {via.length > 0 && (
        <div className="ask-quiet-group">
          <StatusLine level="info" word="Mentioned in the retrieved judgments.">
            Quoted inside a retrieved judgment, not itself in the collection.
          </StatusLine>
          <ul className="ask-quiet-list">
            {via.map((c) => (
              <li key={c}>{c}</li>
            ))}
          </ul>
        </div>
      )}
      {echoed.length > 0 && (
        <div className="ask-quiet-group">
          <StatusLine level="notice" word="From your question.">
            Not found in the {CORPUS.judgments} judgments.
          </StatusLine>
          <ul className="ask-quiet-list">
            {echoed.map((c) => (
              <li key={c}>{c}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
