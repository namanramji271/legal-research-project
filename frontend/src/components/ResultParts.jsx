import { useLayoutEffect, useRef, useState } from "react";
import Icon from "./Icon.jsx";
import Popover from "./Popover.jsx";
import StatusLine from "./StatusLine.jsx";
import { MappingBadge, SectionChip } from "./SectionChip.jsx";
import { TranslationEvidence } from "./EvidenceVisuals.jsx";
import { CORPUS } from "../evidence.js";
import { splitCaseName } from "../utils/caseName.js";
import { NOT_USER_WORDS } from "../utils/resultWords.js";
import { useMappingAll } from "../mappingData.js";

/**
 * The pieces of a result row (DESIGN.md "Result rows", shape-plan 2.2-2.4, preview D S2/S6/S7),
 * shared by Search, Counter-arguments and Upload.
 */

const LEVELS = { "Strong match": [3, "Strong"], "Moderate match": [2, "Moderate"], "Weak match": [1, "Weak"] };

/** X4: three steps plus the word. Fills once when results arrive (CSS); never colour alone. */
export function MatchMeter({ label }) {
  const level = LEVELS[label];
  if (!level) return null;
  const [n, word] = level;
  return (
    <span className="match-meter" data-level={n}>
      <span className="match-meter-steps" aria-hidden="true">
        {[1, 2, 3].map((i) => (
          <span key={i} className={`match-meter-step${i <= n ? " is-on" : ""}`} style={{ "--i": i }} />
        ))}
      </span>
      <span className="match-meter-word">
        <span className="visually-hidden">Match: </span>
        {word}
      </span>
    </span>
  );
}

const WORDING_RETAINED = "wording retained";
const MAX_BADGES = 4;

function badgeNote(entry) {
  const note = entry.note?.trim();
  if (!note) return null;
  return entry.changed || note.toLowerCase() !== WORDING_RETAINED ? note : null;
}

/**
 * X3 / S6: "IPC 302 → BNS 103(1)" badges from `bns_equivalents` ({ipc, bns, title, changed, note}).
 * Each mapped badge is a doorway: a popover with the title, the note and "Open in IPC ↔ BNS".
 * Unmapped: "IPC 511 · no BNS mapping in this tool". Six or more: the first 4 and "+n more".
 */
export function SectionBadges({ equivalents, ipcSections, onOpenSection }) {
  const [showAll, setShowAll] = useState(false);
  const items =
    Array.isArray(equivalents) && equivalents.length > 0
      ? equivalents
      : (ipcSections || []).map((ipc) => ({ ipc, bns: undefined }));
  if (items.length === 0) return null;
  const limit = items.length >= 6 && !showAll ? MAX_BADGES : items.length;
  const shown = items.slice(0, limit);

  return (
    <ul className="sec-badges" aria-label="IPC sections cited and their BNS equivalents">
      {shown.map((entry) => {
        if (entry.bns === undefined) {
          return (
            <li key={entry.ipc}>
              <SectionChip code="IPC" number={entry.ipc} />
            </li>
          );
        }
        if (!entry.bns) {
          return (
            <li key={entry.ipc} className="sec-badge-none">
              <SectionChip code="IPC" number={entry.ipc} />
              <span>no BNS mapping in this tool</span>
            </li>
          );
        }
        const note = badgeNote(entry);
        return (
          <li key={entry.ipc}>
            <Popover
              title={`IPC ${entry.ipc} → BNS ${entry.bns}`}
              triggerClassName="sec-badge-button"
              triggerLabel={`IPC ${entry.ipc} is BNS ${entry.bns}${entry.changed ? ", changed" : ""}: details`}
              triggerContent={<MappingBadge ipc={entry.ipc} bns={entry.bns} changed={entry.changed} />}
            >
              {entry.title && <p className="sec-badge-title">{entry.title}</p>}
              {entry.changed && (
                <StatusLine level="notice" word="Changed in BNS.">
                  {note || "The BNS wording differs from IPC."}
                </StatusLine>
              )}
              {!entry.changed && <p>{note ? note : "Same wording in BNS."}</p>}
              {onOpenSection && (
                <button
                  type="button"
                  className="text-link"
                  onClick={() => onOpenSection({ code: "IPC", section: entry.ipc })}
                >
                  Open IPC {entry.ipc} in IPC ↔ BNS →
                </button>
              )}
            </Popover>
          </li>
        );
      })}
      {items.length > limit && (
        <li>
          <button type="button" className="text-link sec-badges-more" onClick={() => setShowAll(true)}>
            +{items.length - limit} more
          </button>
        </li>
      )}
    </ul>
  );
}

/** S2 plate: BNS filled petrol, IPC outlined ochre; the IPC half slides out once (reduced: in place).
 * `ipcFirst` puts the IPC half first (an IPC lookup reads IPC 302 → BNS 103(1)). */
export function SectionPlate({ bns, ipc, ipcFirst = false }) {
  return (
    <span className={`sec-plate${ipcFirst ? " is-ipc-first" : ""}`} aria-hidden="true">
      <span className="sec-plate-bns">
        <small>BNS</small>
        {bns}
      </span>
      <span className="sec-plate-ipc">
        <small>IPC</small>
        {ipc}
      </span>
    </span>
  );
}

/**
 * S2 + S3: the translation Notice ("BNS 103 is IPC 302 (Murder). The judgments cite IPC numbers, so this
 * search used IPC 302.") with "How translation helps"; unmapped BNS numbers get a "Not in this tool" Notice.
 */
/**
 * What the reader must know about a translated pair, from /mapping/all (mapping_summaries.json):
 * the key difference when the pair changed, and its legal status (IPC 303 struck down, BNS 106(2)
 * not in force). Display only: the /ask and /search requests and the Gemini prompt are unchanged.
 */
function pairNotes(t, rowsByIpc) {
  const row = rowsByIpc[String(t.ipc).toUpperCase()];
  if (!row) return [];
  const notes = [];
  if (row.changed && row.key_difference) {
    notes.push(`BNS ${t.bns} differs from IPC ${t.ipc}: ${row.key_difference}; the judgments discuss the IPC wording.`);
  }
  if (row.status_note) notes.push(row.status_note);
  return notes;
}

/** The status note of the row whose note names this unmapped BNS sub-section (BNS 106(2)). */
function unmappedNote(t, rows) {
  return rows.find((r) => r.status_note && r.status_note.includes(`BNS ${t.bns}`))?.status_note || null;
}

export function TranslationNotice({ translations, onNavigate }) {
  const mappingAll = useMappingAll();
  const items = Array.isArray(translations) ? translations : [];
  if (items.length === 0) return null;
  const mapped = items.filter((t) => t.ipc);
  const unmapped = items.filter((t) => !t.ipc);
  const used = mapped.map((t) => `IPC ${t.ipc}`).join(", ");
  const rows = mappingAll.data?.rows || [];
  const rowsByIpc = Object.fromEntries(rows.map((r) => [String(r.ipc_section).toUpperCase(), r]));
  const notes = mapped.flatMap((t) => pairNotes(t, rowsByIpc));

  return (
    <>
      {mapped.length > 0 && (
        <div className="translation-notice" role="note">
          <span className="translation-plates">
            {mapped.map((t) => (
              <SectionPlate key={t.bns} bns={t.bns} ipc={t.ipc} />
            ))}
          </span>
          <span className="translation-text">
            {mapped.map((t, i) => (
              <span key={t.bns}>
                {i > 0 && " "}
                <strong>
                  BNS {t.bns} is IPC {t.ipc}
                </strong>
                {t.title ? ` (${t.title}).` : "."}
              </span>
            ))}{" "}
            {CORPUS.citesIpc} this search used {used}.
            {notes.map((note) => (
              <span key={note} className="translation-diff">
                {note}
              </span>
            ))}
          </span>
          <Popover
            title="BNS and IPC numbers often mean different things"
            triggerClassName="info-trigger"
            mountOnOpen
            triggerContent={
              <>
                <Icon name="info" />
                How translation helps
              </>
            }
          >
            <TranslationEvidence onNavigate={onNavigate} />
          </Popover>
        </div>
      )}
      {unmapped.map((t) => (
        <StatusLine key={t.bns} level="notice" word="Not in this tool.">
          BNS {t.bns} has no IPC mapping in this tool, so it was searched as typed.
          {unmappedNote(t, rows) && <> {unmappedNote(t, rows)}</>}
        </StatusLine>
      ))}
    </>
  );
}

/**
 * The snippet in Literata with matched terms tinted (brass), clamped to 3 lines with "Show more"
 * only when it overflows. `expanded` is controlled so Enter on a focused row can toggle it.
 */
export function Snippet({ text, terms, expanded, onToggle }) {
  const ref = useRef(null);
  const [overflows, setOverflows] = useState(false);

  useLayoutEffect(() => {
    const node = ref.current;
    if (!node || expanded) return;
    setOverflows(node.scrollHeight > node.clientHeight + 2);
  }, [text, expanded]);

  if (!text) return null;
  const clean = String(text).trim();
  const valid = (terms || []).filter(Boolean);
  let content = clean;
  if (valid.length > 0) {
    const escaped = [...valid].sort((a, b) => b.length - a.length).map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
    const regex = new RegExp(`\\b(${escaped.join("|")})\\b`, "gi");
    content = clean.split(regex).map((part, i) =>
      i % 2 === 1 ? (
        <mark key={i} className="term">
          {part}
        </mark>
      ) : (
        part
      )
    );
  }
  return (
    <>
      <p ref={ref} className={`snippet${expanded ? "" : " is-clamped"}`}>
        {content}
      </p>
      {(overflows || expanded) && (
        <button type="button" className="text-link snippet-toggle" aria-expanded={Boolean(expanded)} onClick={onToggle}>
          {expanded ? "Show less" : "Show more"}
        </button>
      )}
    </>
  );
}

/** S7: a quiet text action with a 16px icon (hover: underline grows, icon nudges). */
export function ResultAction({ icon, children, ...props }) {
  return (
    <button type="button" className="result-action" {...props}>
      {icon}
      <span>{children}</span>
    </button>
  );
}

/** A link that opens the judgment reader (an ordinary link: keyboard, new tab and copy link all
 * work). `href` is a #/judgment/... link from readerLinkFor; nothing when there is none. */
export function ReaderLink({ href, children = "Read the judgment", className = "", ...rest }) {
  if (!href) return null;
  return (
    <a className={`result-action reader-link${className ? ` ${className}` : ""}`} href={href} {...rest}>
      <Icon name="book" />
      <span>{children}</span>
    </a>
  );
}

export const OTHER_REPORT_NOTE = "This passage is from another case printed in the same law report.";

/**
 * S6: one numbered row (the number comes from the <ol> counter). `meter` is the relevance label
 * (Search only), `metaExtra` extra meta spans, `flag` a label such as "Opened from IPC ↔ BNS".
 */
export function ResultRow({
  result,
  meter,
  metaExtra = null,
  flag = null,
  actions = null,
  children = null,
  expanded = false,
  onToggleExpand,
  onOpenSection,
  className = "",
  rowRef,
  matchWords = null,
  hideBadges = false,
  readerHref = null,
  ...rest
}) {
  const { title, cite } = splitCaseName(result.case_name);
  // "Matched on" lists only words the reader typed (matchWords), never "ipc" from a translation.
  const terms = (Array.isArray(result.matched_terms) ? result.matched_terms : []).filter(
    (t) => t && !NOT_USER_WORDS.has(String(t).toLowerCase()) && (!matchWords || matchWords.has(String(t).toLowerCase()))
  );
  return (
    <li
      ref={rowRef}
      className={`result-row${className ? ` ${className}` : ""}`}
      tabIndex={-1}
      data-case={result.case_name}
      onKeyDown={(event) => {
        if (event.key === "Enter" && event.target === event.currentTarget) {
          event.preventDefault();
          onToggleExpand?.();
        }
      }}
      {...rest}
    >
      <h3 className="result-title" title={result.case_name}>
        {title}
      </h3>
      {meter && <MatchMeter label={meter} />}
      {flag && <p className="result-flag">{flag}</p>}
      <p className="result-meta">
        {result.court && <span>{result.court}</span>}
        {result.year && <span>{result.year}</span>}
        {cite && <span>{cite}</span>}
        {metaExtra}
      </p>
      {!hideBadges && (
        <SectionBadges equivalents={result.bns_equivalents} ipcSections={result.ipc_sections} onOpenSection={onOpenSection} />
      )}
      {result.from_other_report && (
        <StatusLine level="caution" className="result-other-report">{OTHER_REPORT_NOTE}</StatusLine>
      )}
      <Snippet text={result.snippet} terms={terms} expanded={expanded} onToggle={onToggleExpand} />
      {terms.length > 0 && (
        <p className="result-matched">
          <span className="result-matched-label">Matched on </span>
          {terms.join(" · ")}
        </p>
      )}
      {(actions || readerHref) && (
        <div className="result-actions">
          <ReaderLink href={readerHref} aria-label={`Read the judgment: ${title}`} />
          {actions}
        </div>
      )}
      {children}
    </li>
  );
}

/** Loading: skeleton rows in the final layout (no spinner as well). */
export function SkeletonRows({ count = 3 }) {
  return (
    <ol className="result-list skeleton-list" aria-hidden="true">
      {Array.from({ length: count }, (_, i) => (
        <li key={i} className="result-row skeleton-row">
          <span className="skeleton-bar skeleton-title" />
          <span className="skeleton-bar skeleton-meta" />
          <span className="skeleton-bar skeleton-body" />
          <span className="skeleton-bar skeleton-body skeleton-short" />
        </li>
      ))}
    </ol>
  );
}
