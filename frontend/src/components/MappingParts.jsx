import { useId, useMemo, useRef, useState } from "react";
import StatusLine from "./StatusLine.jsx";
import { SectionChip } from "./SectionChip.jsx";
import { ReaderLink, SectionPlate } from "./ResultParts.jsx";
import { splitCaseName } from "../utils/caseName.js";
import { baseNumber, coverageText } from "../landing/sectionLookup.js";
import { collisionMap } from "../mappingData.js";
import { CORPUS, OFFICIAL } from "../evidence.js";
import { changeGroups, opText, sameWording } from "../diffText.js";
import { prefersReducedMotion } from "../landing/motion.js";
import { readerLinkFor } from "../utils/readerLink.js";

// IPC <-> BNS page parts (preview D M1-M6; shape-plan 4.3). Every section number, pair and
// collision comes from the API (/mapping/detail, /mapping/all); none is written here.

const BASIS_LABELS = {
  csv_note: "mapping note",
  confirmed_extra_note: "confirmed-mapping source",
  text_comparison: "comparison of the official texts",
};

const CODE_NAMES = { IPC: "Indian Penal Code, 1860", BNS: "Bharatiya Nyaya Sanhita, 2023" };

/** Text with "\n" paragraph breaks, as React nodes. */
function Paragraphs({ text }) {
  const parts = String(text || "").split("\n");
  return parts.map((part, index) => (
    <span key={index}>
      {part}
      {index < parts.length - 1 && <br />}
    </span>
  ));
}

/* ── M1: the IPC | BNS segmented control ──────────────────────────────────────────────────── */
export function CodeToggle({ value, onChange, label = "Code" }) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {["IPC", "BNS"].map((code) => (
        <button
          key={code}
          type="button"
          className={`seg-btn seg-btn-${code.toLowerCase()}`}
          aria-pressed={value === code}
          onClick={() => onChange(code)}
        >
          {code}
        </button>
      ))}
    </div>
  );
}

/* ── M2: collision. Code chosen (toggle, "IPC 302", a link): one Notice line. Bare number: Caution. ── */
export function CollisionCaution({ collision, current, onPick, explicit = false }) {
  if (!collision) return null;
  const n = collision.number;
  if (explicit && collision[current]) {
    const other = current === "IPC" ? "BNS" : "IPC";
    return (
      <StatusLine level="notice" as="div" className="map-collision-notice">
        <span>
          {other} {collision[other].section} is a different offence: {collision[other].title}
        </span>{" "}
        ·{" "}
        <button type="button" className="text-link" onClick={() => onPick(other, n)}>
          Show {other} {collision[other].section}
        </button>
      </StatusLine>
    );
  }
  return (
    <div className="map-collision" role="note" aria-labelledby={`collision-${n}`}>
      <StatusLine level="caution" word="Collision." as="div">
        <span id={`collision-${n}`}>Section {n} means different things in the two codes.</span>
        <dl className="map-collision-list">
          {["IPC", "BNS"].map((code) => (
            <div key={code} className={`map-collision-row is-${code.toLowerCase()}`}>
              <dt>
                <SectionChip code={code} number={collision[code].section} />
              </dt>
              <dd>{collision[code].title}</dd>
            </div>
          ))}
        </dl>
        <p className="map-collision-note">
          In Search, a bare &ldquo;Section {n}&rdquo; is read as IPC {n} ({CORPUS.citesIpcClause}); write
          &ldquo;BNS {n}&rdquo; to search for the BNS section.
        </p>
        <div className="map-collision-actions">
          <span>Showing:</span>
          {["IPC", "BNS"].map((code) => (
            <button
              key={code}
              type="button"
              className="btn-quiet btn-sm"
              aria-pressed={current === code}
              onClick={() => onPick(code, n)}
            >
              {code} {n}
            </button>
          ))}
        </div>
      </StatusLine>
    </div>
  );
}

/* ── M3: the map line ─────────────────────────────────────────────────────────────────────── */
/**
 * The tag beside the map line, from the word diff of the stored texts (so it can't contradict the
 * redline or a "What changed" note about structure or scope): "Same wording (103(1))" or "Wording
 * changed". Without both texts it falls back to the mapping's changed flag, and says nothing for
 * an unchanged one.
 */
function wordingTag(mapping, changed, diff) {
  if (Array.isArray(diff)) {
    return sameWording(diff)
      ? { text: `Same wording (${mapping.bns_section})`, changed: false }
      : { text: "Wording changed", changed: true };
  }
  return changed ? { text: "Changed", changed: true } : null;
}

export function MapLine({ mapping, changed, diff, lookedUp = "BNS" }) {
  const ipcFirst = lookedUp === "IPC";
  const tag = wordingTag(mapping, changed, diff);
  return (
    <div className="map-line">
      <h2 className="map-line-title">
        <SectionPlate bns={mapping.bns_section} ipc={mapping.ipc_section} ipcFirst={ipcFirst} />
        <span className="visually-hidden">
          {ipcFirst
            ? `IPC ${mapping.ipc_section} is BNS ${mapping.bns_section}: `
            : `BNS ${mapping.bns_section} is IPC ${mapping.ipc_section}: `}
        </span>
        <span>{mapping.title}</span>
      </h2>
      {tag && <span className={`map-tag${tag.changed ? " is-changed" : ""}`}>{tag.text}</span>}
    </div>
  );
}

const STATUS_WORDS = {
  struck_down: "Struck down.",
  partly_not_in_force: "Partly not in force.",
};

/** The pair's legal status (mapping_summaries status / status_note), e.g. IPC 303 struck down in 1983. */
export function LegalStatus({ summary }) {
  if (!summary?.status_note) return null;
  return (
    <StatusLine level="caution" word={STATUS_WORDS[summary.status] || "Legal status."} as="div" className="map-status">
      {summary.status_note}
    </StatusLine>
  );
}

/** "What changed", in plain words, with the summary's basis kept. */
export function WhatChanged({ summary, notes: rawNotes }) {
  // A summary built from the CSV note already says what the note says: showing both only repeats it.
  // Notes the summary was not built from (the confirmed extras' source line) still add something.
  const notes = summary?.based_on?.includes("csv_note") ? null : rawNotes;
  if (!summary && !notes) return null;
  return (
    <div className="map-what">
      {summary && (
        <p className="map-summary">
          <strong>What changed:</strong> {summary.summary}{" "}
          <span className="map-caption">
            Based on: {summary.based_on.map((b) => BASIS_LABELS[b] || b).join(" and ")}.
          </span>
        </p>
      )}
      {notes && <p className="map-caption map-notes">{notes}</p>}
    </div>
  );
}

/* ── Official texts ───────────────────────────────────────────────────────────────────────── */
function Illustrations({ blocks, label = "Illustrations" }) {
  const count = (blocks || []).reduce((sum, block) => sum + block.items.length, 0);
  if (count === 0) return null;
  return (
    <details className="map-illustrations">
      <summary>
        {label} ({count})
      </summary>
      {blocks.map((block, index) => (
        <div key={index}>
          {block.after && <p className="map-caption">After: {block.after}</p>}
          <ul>
            {block.items.map((item, i) => (
              <li key={i}>{item}</li>
            ))}
          </ul>
        </div>
      ))}
    </details>
  );
}

export function SectionText({ entry, code, section, headingLevel = 4 }) {
  const Heading = headingLevel === 3 ? "h3" : "h4";
  return (
    <div className="map-text">
      <Heading className="map-text-title">
        <SectionChip code={code} number={entry?.section || section} />
        <span>{entry ? entry.title : CODE_NAMES[code]}</span>
      </Heading>
      {!entry ? (
        <p className="map-caption">The official text of this section is not stored in this tool.</p>
      ) : (
        <>
          {entry.extract_of && <p className="map-caption">Sub-section extract of section {entry.extract_of}.</p>}
          <div className="map-statute">
            <Paragraphs text={entry.text} />
          </div>
          <Illustrations blocks={entry.illustrations} />
          <p className="map-caption">
            Source:{" "}
            <a href={entry.source_url} target="_blank" rel="noreferrer">
              India Code
            </a>
            {entry.pdf_pages?.length > 0 && ` (PDF p. ${entry.pdf_pages.join(", ")})`} · retrieved {entry.retrieved_on}
            {entry.code === "IPC" && " · consolidated text as amended up to 2019"}
          </p>
        </>
      )}
    </div>
  );
}

/* ── M6: the official texts as a redline (Track changes) ──────────────────────────────────── */
const VIEWS = [
  { id: "ipc", label: "IPC" },
  { id: "changes", label: "Changes" },
  { id: "bns", label: "BNS" },
];

function SourceLine({ entry }) {
  if (!entry) return null;
  return (
    <div className="rl-source">
      <p className="map-caption">
        <SectionChip code={entry.code} number={entry.section} />{" "}
        {entry.extract_of && `Sub-section extract of section ${entry.extract_of}. `}
        Source:{" "}
        <a href={entry.source_url} target="_blank" rel="noreferrer">
          India Code
        </a>
        {entry.pdf_pages?.length > 0 && ` (PDF p. ${entry.pdf_pages.join(", ")})`} · retrieved {entry.retrieved_on}
        {entry.code === "IPC" && " · consolidated text as amended up to 2019"}
      </p>
      <Illustrations blocks={entry.illustrations} label={`${entry.code} ${entry.section}: illustrations`} />
    </div>
  );
}

const CONTEXT_WORDS = 4;

/** A few words of shared text before or after a change, on one side ("ipc" or "bns"). */
function contextWords(op, side, where) {
  if (!op || op.op !== "equal") return "";
  const words = opText(op, side).replace(/\s+/g, " ").trim().split(" ").filter(Boolean);
  if (words.length === 0) return "";
  const cut = where === "before" ? words.slice(-CONTEXT_WORDS) : words.slice(0, CONTEXT_WORDS);
  const more = words.length > CONTEXT_WORDS;
  return where === "before" ? `${more ? "…" : ""}${cut.join(" ")} ` : ` ${cut.join(" ")}${more ? "…" : ""}`;
}

/** One side of a change row: context, the changed words (struck or tinted), context. */
function ChangeSide({ ops, group, side }) {
  const first = group.ops[0];
  const last = group.ops[group.ops.length - 1];
  const kind = side === "ipc" ? "removed" : "added";
  const words = group.ops.filter((i) => ops[i].op === kind).map((i) => ops[i].text.replace(/\n/g, " ")).join(" ");
  const Tag = side === "ipc" ? "del" : "ins";
  return (
    <span className={`rl-row-side is-${side}`}>
      <span className="rl-row-code">{side === "ipc" ? "IPC" : "BNS"}</span>
      <span className="rl-row-text">
        {contextWords(ops[first - 1], side, "before")}
        {words ? (
          <Tag className={side === "ipc" ? "rl-del" : "rl-ins"}>{words}</Tag>
        ) : (
          <span className="rl-row-none">{side === "ipc" ? "(not in IPC)" : "(left out)"}</span>
        )}
        {contextWords(ops[last + 1], side, "after")}
      </span>
    </span>
  );
}

/**
 * The Changes list under the redline: one numbered row per change. Hover, focus or click marks that
 * change in the paragraph above. Focus and click bring it into view only when it is off screen, by
 * the smallest scroll (block "nearest"); hover never scrolls, so nothing moves under the pointer.
 * Up / Down (and Home / End) move between rows.
 */
function ChangesList({ ops, groups, current, onCurrent, textRef }) {
  const listRef = useRef(null);

  function reveal(index) {
    const el = textRef.current?.querySelector(`[data-change="${index}"]`);
    if (!el) return;
    const box = el.getBoundingClientRect();
    if (box.top < 0 || box.bottom > window.innerHeight) {
      el.scrollIntoView({ block: "nearest", behavior: prefersReducedMotion() ? "auto" : "smooth" });
    }
  }

  function onKeyDown(event, index) {
    const keys = { ArrowDown: index + 1, ArrowUp: index - 1, Home: 0, End: groups.length - 1 };
    if (!(event.key in keys)) return;
    event.preventDefault();
    const next = Math.max(0, Math.min(groups.length - 1, keys[event.key]));
    listRef.current?.querySelectorAll(".rl-row")[next]?.focus();
  }

  return (
    <ol className="rl-rows" ref={listRef} aria-label="Changes" onPointerLeave={() => onCurrent(-1)}>
      {groups.map((group) => (
        <li key={group.index}>
          <button
            type="button"
            className={`rl-row${group.index === current ? " is-current" : ""}`}
            aria-current={group.index === current ? "true" : undefined}
            onPointerEnter={(event) => {
              if (event.pointerType === "mouse") onCurrent(group.index);
            }}
            onFocus={() => {
              onCurrent(group.index);
              reveal(group.index);
            }}
            onClick={() => {
              onCurrent(group.index);
              reveal(group.index);
            }}
            onKeyDown={(event) => onKeyDown(event, group.index)}
          >
            <span className="rl-row-n" aria-hidden="true">
              {group.index + 1}
            </span>
            <ChangeSide ops={ops} group={group} side="ipc" />
            <ChangeSide ops={ops} group={group} side="bns" />
          </button>
        </li>
      ))}
    </ol>
  );
}

/**
 * One paragraph: words only in the IPC text struck in ochre, words only in the BNS text tinted petrol.
 * IPC | Changes | BNS switches to either text exactly as stored. Under it, the Changes list (one row
 * per change, in reading order; a deletion next to its replacement is one change) marks a change in
 * the paragraph without moving the page under the pointer. Punctuation alone and a leading clause
 * label such as "(1)" are not changes (backend section_texts.word_diff). `showSources: false` leaves
 * out the source lines (the landing page shows its own).
 */
export function Redline({ result, showSources = true, title }) {
  const { mapping, diff, diff_stats: stats } = result;
  const [view, setView] = useState("changes");
  const [current, setCurrent] = useState(-1);
  const textRef = useRef(null);
  const headingId = useId();
  const groups = useMemo(() => changeGroups(diff), [diff]);
  const ipc = `IPC ${mapping.ipc_section}`;
  const bns = `BNS ${mapping.bns_section}`;

  if (!diff) {
    // A text is missing: show what is stored.
    return (
      <section className="map-panel redline" aria-labelledby={headingId}>
        <h3 id={headingId} className="map-panel-title">
          Official texts
        </h3>
        <div className="map-texts-cols">
          <SectionText entry={result.ipc_text} code="IPC" section={mapping.ipc_section} />
          <SectionText entry={result.bns_text} code="BNS" section={mapping.bns_section} />
        </div>
      </section>
    );
  }

  const same = groups.length === 0;
  const side = view === "ipc" ? "ipc" : "bns";
  const groupOf = new Map(groups.flatMap((g) => g.ops.map((i) => [i, g.index])));

  // The paragraph: plain text for IPC / BNS; for Changes, shared words with each change's ops
  // wrapped together (data-change = its index, for Previous / Next).
  const segments = [];
  diff.forEach((op, i) => {
    const marked = op.op === "removed" || op.op === "added";
    if (view === "changes" && marked) {
      const last = segments[segments.length - 1];
      const g = groupOf.get(i);
      if (last?.group === g) last.ops.push(op);
      else segments.push({ key: i, group: g, ops: [op] });
      return;
    }
    const text = view === "changes" ? (op.op === "label" ? op.text : opText(op, "bns")) : opText(op, side);
    if (text) segments.push({ key: i, text });
  });
  const firstText = (s) => (s.text ?? s.ops[0].text);
  const lastText = (s) => (s.text ?? s.ops[s.ops.length - 1].text);
  const space = (a, b) => (a && !a.endsWith("\n") && !b.startsWith("\n") ? " " : "");
  const nodes = segments.map((s, n) => {
    const before = n > 0 ? space(lastText(segments[n - 1]), firstText(s)) : "";
    if (s.text !== undefined) {
      return (
        <span key={s.key}>
          {before}
          <Paragraphs text={s.text} />
        </span>
      );
    }
    return (
      <span key={s.key}>
        {before}
        <span className={`rl-change${s.group === current ? " is-current" : ""}`} data-change={s.group}>
          {s.ops.map((op, k) => {
            const Tag = op.op === "removed" ? "del" : "ins";
            return (
              <span key={k}>
                {k > 0 ? space(s.ops[k - 1].text, op.text) : ""}
                <Tag className={op.op === "removed" ? "rl-del" : "rl-ins"}>
                  <Paragraphs text={op.text} />
                </Tag>
              </span>
            );
          })}
        </span>
      </span>
    );
  });

  return (
    <section className="map-panel redline" aria-labelledby={headingId}>
      <div className="rl-head">
        <h3 id={headingId} className="map-panel-title">
          {title || `Official texts: ${ipc} → ${bns}`}
        </h3>
        <div className="seg" role="group" aria-label="Show">
          {VIEWS.map((v) => (
            <button
              key={v.id}
              type="button"
              className={`seg-btn${v.id === "ipc" ? " seg-btn-ipc" : v.id === "bns" ? " seg-btn-bns" : ""}`}
              aria-pressed={view === v.id}
              onClick={() => setView(v.id)}
            >
              {v.label}
            </button>
          ))}
        </div>
      </div>

      {same ? (
        <p className="rl-same">
          {ipc} and {bns} read the same, word for word (punctuation aside).
        </p>
      ) : view === "changes" ? (
        <p className="rl-key">
          <del className="rl-del">Struck</del> only in {ipc} · <ins className="rl-ins">tinted</ins> only in {bns}
        </p>
      ) : (
        <p className="rl-key">
          {view === "ipc" ? ipc : bns} as stored, {view === "ipc" ? CODE_NAMES.IPC : CODE_NAMES.BNS}.
        </p>
      )}

      <p ref={textRef} className="rl-text" data-view={view}>
        {nodes}
      </p>

      {!same && view === "changes" && (
        <>
          <h4 className="rl-rows-title">
            {groups.length} {groups.length === 1 ? "change" : "changes"}
          </h4>
          <ChangesList ops={diff} groups={groups} current={current} onCurrent={setCurrent} textRef={textRef} />
        </>
      )}

      {!same && stats && (
        <p className="map-caption">
          {stats.removed} {stats.removed === 1 ? "word" : "words"} only in {ipc}, {stats.added} only in {bns}.
          Punctuation, brackets, capitals and a leading clause label such as “(1)” are not counted as changes.
        </p>
      )}
      {showSources && (
        <div className="rl-sources">
          <SourceLine entry={result.ipc_text} />
          <SourceLine entry={result.bns_text} />
        </div>
      )}
    </section>
  );
}

/* ── M4: cases in this collection, per decision year ──────────────────────────────────────── */
export function YearChart({ cases }) {
  if (!cases) {
    return (
      <section className="map-panel">
        <h3 className="map-panel-title">Cases in this collection</h3>
        <p className="map-caption">The judgment collection is not available on this server.</p>
      </section>
    );
  }
  const byYear = cases.by_year || [];
  const head = (
    <p className="yr-head">
      <strong>
        {cases.count} of {cases.corpus_size}
      </strong>{" "}
      judgments list IPC {cases.ipc_section}
      {cases.year_range ? ` (${cases.year_range[0]}–${cases.year_range[1]})` : ""}.
    </p>
  );
  if (byYear.length === 0) {
    return (
      <section className="map-panel">
        <h3 className="map-panel-title">Cases in this collection</h3>
        {head}
      </section>
    );
  }
  const y0 = byYear[0].year;
  const y1 = byYear[byYear.length - 1].year;
  const max = Math.max(...byYear.map((y) => y.count));
  const peak = byYear.reduce((a, y) => (y.count > a.count ? y : a), byYear[0]);
  const W = 300;
  const H = 64;
  const bw = W / (y1 - y0 + 1);
  return (
    <section className="map-panel">
      <h3 className="map-panel-title">Cases in this collection</h3>
      {head}
      <svg
        className="yr-chart"
        viewBox={`0 0 ${W} ${H}`}
        preserveAspectRatio="none"
        role="img"
        aria-label={`Judgments listing IPC ${cases.ipc_section} per decision year, ${y0} to ${y1}; most in ${peak.year} (${peak.count}).`}
      >
        {byYear.map((y) => {
          const h = Math.max(2, (y.count / max) * (H - 4));
          return (
            <rect key={y.year} x={(y.year - y0) * bw} y={H - h} width={Math.max(1, bw - 1)} height={h}>
              <title>
                {y.year}: {y.count}
              </title>
            </rect>
          );
        })}
      </svg>
      <p className="yr-axis" aria-hidden="true">
        <span>{y0}</span>
        <span>
          most: {peak.year} ({peak.count})
        </span>
        <span>{y1}</span>
      </p>
    </section>
  );
}

/** The section metadata does not list this IPC section: say so, without implying no judgment applies it. */
export function NoCases({ cases }) {
  return (
    <StatusLine level="notice" word="Not tagged in this collection." as="div" className="map-no-cases">
      Section metadata covers only {CORPUS.sections}; IPC {cases.ipc_section} is not tagged, so there is no chart or
      case list. Judgments in the collection may still apply IPC {cases.ipc_section}.
    </StatusLine>
  );
}

/* ── M5: most specific first ──────────────────────────────────────────────────────────────── */
export function TopCases({ cases, onSearchCase }) {
  if (!cases || cases.top.length === 0) return null;
  return (
    <section className="map-panel">
      <h3 className="map-panel-title">Most specific first</h3>
      <ol className="map-cases">
        {cases.top.map((item) => {
          const title = splitCaseName(item.title).title;
          return (
            <li key={item.case_name}>
              {onSearchCase ? (
                <button
                  type="button"
                  className="map-case-title map-case-link"
                  onClick={() => onSearchCase(item)}
                  aria-label={`${title}${item.note ? ` (${item.note})` : ""}: search this case`}
                >
                  {title}
                </button>
              ) : (
                <span className="map-case-title">{title}</span>
              )}
              {item.note && <span className="map-case-note">{item.note}</span>}
              <span className="map-case-meta">
                {item.year} · IPC {item.ipc_sections.join(", ")}
              </span>
              <ReaderLink
                className="map-case-read"
                href={readerLinkFor({ docId: item.doc_id })}
                aria-label={`Read the judgment: ${title}`}
              />
            </li>
          );
        })}
      </ol>
      <p className="map-caption">
        Counted from the judgments&apos; IPC-section metadata. Order: {cases.order_rule}
        {onSearchCase
          ? " Choose a case to search for it."
          : " Judgment search is available to lawyers and judges."}
      </p>
    </section>
  );
}

/* ── Empty state: the renumbering overview (shape-plan 4.3) ───────────────────────────────── */

let overviewDrawn = false; // the lines draw once per page load

/** Mapped rows grouped into runs of consecutive IPC numbers (the table's own order). */
function blocksOf(rows) {
  const blocks = [];
  for (const row of rows) {
    const n = parseInt(row.ipc_section, 10);
    const last = blocks[blocks.length - 1];
    if (last && (n === last.end || n === last.end + 1)) {
      last.rows.push(row);
      last.end = n;
    } else {
      blocks.push({ rows: [row], end: n });
    }
  }
  return blocks;
}

function titleOf(row, code) {
  if (row.confirmed_extra) return row.title;
  return (code === "IPC" ? row.ipc_title : row.bns_title) || row.title;
}

/**
 * Two number lines (IPC above, BNS below) joined where a section maps; a number both codes use
 * for different offences carries the collision mark. Arrow keys move along a line, Up/Down
 * switch lines, Enter opens the section. Hover or focus highlights the pair and the collision twin.
 */
export function MappingOverview({ data, onOpen, highlight = null }) {
  const rows = useMemo(() => data?.rows || [], [data]);
  const collisions = useMemo(() => collisionMap(data), [data]);
  const blocks = useMemo(() => blocksOf(rows), [rows]);
  const [active, setActive] = useState(null); // { code, index }
  const [cursor, setCursor] = useState({ IPC: 0, BNS: 0 });
  const refs = useRef({ IPC: [], BNS: [] });
  const [draw] = useState(() => {
    const first = !overviewDrawn;
    overviewDrawn = true;
    return first;
  });

  const collisionCount = useMemo(() => {
    const onLines = new Set();
    rows.forEach((r) => {
      [r.ipc_section, r.bns_section].forEach((s) => {
        if (collisions[baseNumber(s)]) onLines.add(baseNumber(s));
      });
    });
    return onLines.size;
  }, [rows, collisions]);

  if (rows.length === 0) return null;

  const sectionOf = (row, code) => (code === "IPC" ? row.ipc_section : row.bns_section);
  const activeRow = active ? rows[active.index] : null;
  const activeBase = activeRow ? baseNumber(sectionOf(activeRow, active.code)) : null;

  function labelFor(row, code) {
    const other = code === "IPC" ? "BNS" : "IPC";
    const section = sectionOf(row, code);
    const twin = collisions[baseNumber(section)];
    const twinText = twin ? ` Collision: ${other} ${twin[other].section} is a different section, ${twin[other].title}.` : "";
    return `${code} ${section}, ${titleOf(row, code)}, maps to ${other} ${sectionOf(row, other)}.${twinText}`;
  }

  function move(code, index) {
    const next = Math.max(0, Math.min(rows.length - 1, index));
    setCursor((c) => ({ ...c, [code]: next }));
    refs.current[code][next]?.focus();
  }

  function onKeyDown(event, code, index) {
    const other = code === "IPC" ? "BNS" : "IPC";
    const keys = {
      ArrowRight: () => move(code, index + 1),
      ArrowLeft: () => move(code, index - 1),
      Home: () => move(code, 0),
      End: () => move(code, rows.length - 1),
      ArrowDown: () => code === "IPC" && move(other, index),
      ArrowUp: () => code === "BNS" && move(other, index),
    };
    if (keys[event.key]) {
      event.preventDefault();
      keys[event.key]();
    }
  }

  function numberButton(row, index, code) {
    const section = sectionOf(row, code);
    const base = baseNumber(section);
    const isCollision = Boolean(collisions[base]);
    const isPair = active && active.index === index;
    const isTwin = active && !isPair && active.code !== code && base === activeBase;
    const isHighlight = highlight && highlight.code === code && baseNumber(highlight.section) === base;
    return (
      <button
        type="button"
        ref={(el) => {
          refs.current[code][index] = el;
        }}
        className={[
          "ov-num",
          `ov-num-${code.toLowerCase()}`,
          isCollision && "is-collision",
          isPair && "is-pair",
          isTwin && "is-twin",
          isHighlight && "is-current",
        ]
          .filter(Boolean)
          .join(" ")}
        tabIndex={cursor[code] === index ? 0 : -1}
        aria-label={labelFor(row, code)}
        onMouseEnter={() => setActive({ code, index })}
        onMouseLeave={() => setActive(null)}
        onFocus={() => {
          setActive({ code, index });
          setCursor((c) => ({ ...c, [code]: index }));
        }}
        onBlur={() => setActive(null)}
        onKeyDown={(event) => onKeyDown(event, code, index)}
        onClick={() => onOpen(code, section)}
      >
        {section}
        {isCollision && <span className="ov-mark" aria-hidden="true" />}
      </button>
    );
  }

  let index = -1;
  return (
    <section className={`map-overview${draw ? " is-drawing" : ""}`} aria-labelledby="ov-title">
      <h2 id="ov-title" className="block-title">
        Every section this tool maps
      </h2>
      <p className="block-lede">
        IPC numbers above, the BNS numbers they became below. Choose one to open it.
      </p>
      <div className="ov-legend" aria-hidden="true">
        <span>
          <span className="ov-key ov-key-ipc">IPC</span> Indian Penal Code
        </span>
        <span>
          <span className="ov-key ov-key-bns">BNS</span> Bharatiya Nyaya Sanhita
        </span>
        <span>
          <span className="ov-key ov-key-collision">
            <span className="ov-mark" />
          </span>
          used by both codes for different sections ({collisionCount})
        </span>
      </div>
      <div className="ov-lines">
        <span className="visually-hidden">
          Two number lines: IPC sections, then the BNS sections they map to. Use the arrow keys to move along a line and
          up or down to switch lines.
        </span>
        {blocks.map((block) => (
          <div key={block.rows[0].ipc_section} className="ov-block">
            <span className="ov-block-label" aria-hidden="true">
              IPC {block.rows[0].ipc_section}
              {block.rows.length > 1 ? `–${block.rows[block.rows.length - 1].ipc_section}` : ""}
            </span>
            <ul className="ov-pairs" role="list">
              {block.rows.map((row) => {
                index += 1;
                const i = index;
                return (
                  <li key={row.ipc_section} className="ov-pair" style={{ "--i": i }}>
                    {numberButton(row, i, "IPC")}
                    <span className={`ov-link${active && active.index === i ? " is-pair" : ""}`} aria-hidden="true" />
                    {numberButton(row, i, "BNS")}
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </div>
      <p className="ov-caption" aria-hidden="true">
        {activeRow ? labelFor(activeRow, active.code) : " "}
      </p>
      <p className="map-caption">
        {coverageText(rows)}: {data.table_size} mappings in the table plus {data.confirmed_extras} confirmed for
        translation. Official texts from India Code.
      </p>
    </section>
  );
}

/* ── "Not in this tool" ───────────────────────────────────────────────────────────────────── */
export function NotInTool({ message, data }) {
  return (
    <StatusLine level="notice" word="Not in this tool." as="div" className="map-not-in">
      {/\.\s*$/.test(message || "") ? message : `${message}.`}
      {data?.rows?.length > 0 && <> This tool maps {coverageText(data.rows)}, listed below.</>} Every BNS section is
      in the{" "}
      <a href={OFFICIAL.bnsActUrl} target="_blank" rel="noopener noreferrer">
        official BNS text on India Code
      </a>
      .
    </StatusLine>
  );
}
