import { useId, useMemo, useRef, useState } from "react";
import StatusLine from "./StatusLine.jsx";
import { SectionChip } from "./SectionChip.jsx";
import { SectionPlate } from "./ResultParts.jsx";
import { splitCaseName } from "../utils/caseName.js";
import { baseNumber, coverageText } from "../landing/sectionLookup.js";
import { collisionMap } from "../mappingData.js";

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

/** A space between two diff ops unless a line break already separates them. */
function gap(prev, op) {
  return prev && !prev.text.endsWith("\n") && !op.text.startsWith("\n") ? " " : "";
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

/* ── M2: collision Caution ────────────────────────────────────────────────────────────────── */
export function CollisionCaution({ collision, current, onPick }) {
  if (!collision) return null;
  const n = collision.number;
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
          In Search, a bare &ldquo;Section {n}&rdquo; is read as IPC {n} (the judgments predate BNS); write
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
export function MapLine({ mapping, changed }) {
  return (
    <div className="map-line">
      <h2 className="map-line-title">
        <SectionPlate bns={mapping.bns_section} ipc={mapping.ipc_section} />
        <span className="visually-hidden">
          IPC {mapping.ipc_section} is BNS {mapping.bns_section}:{" "}
        </span>
        <span>{mapping.title}</span>
      </h2>
      {changed !== null && changed !== undefined && (
        <span className={`map-tag${changed ? " is-changed" : ""}`}>{changed ? "Changed" : "Unchanged"}</span>
      )}
    </div>
  );
}

/** "What changed", in plain words, with the summary's basis kept. */
export function WhatChanged({ summary, notes }) {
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

/* ── M6: the law-change slider ────────────────────────────────────────────────────────────── */
/**
 * One text that moves from the IPC section to the BNS section: each arrow-key step flips one change
 * in reading order (a removed IPC word disappears, an added BNS word appears). The statute text
 * is never altered: at either end it reads exactly as stored.
 */
export function LawChange({ result }) {
  const { mapping, diff, diff_stats: stats } = result;
  const changes = useMemo(() => (diff || []).filter((op) => op.op === "removed" || op.op === "added").length, [diff]);
  const [step, setStep] = useState(0);
  const sliderId = useId();
  const ipc = `IPC ${mapping.ipc_section}`;
  const bns = `BNS ${mapping.bns_section}`;
  if (!diff) return null;
  if (changes === 0) {
    return (
      <section className="map-panel law-change" aria-labelledby={`${sliderId}-h`}>
        <h3 id={`${sliderId}-h`} className="map-panel-title">
          What changed: {ipc} → {bns}
        </h3>
        <p className="lc-status">
          The official texts read the same, word for word (brackets, quotation-mark style and capitals aside).
        </p>
      </section>
    );
  }
  const end = step === 0 ? "ipc" : step === changes ? "bns" : "mid";
  const status =
    end === "ipc"
      ? `Showing ${ipc} as written.`
      : end === "bns"
        ? `Showing ${bns} as written; added words highlighted.`
        : `Moving from ${ipc} to ${bns}: ${step} of ${changes} changes applied.`;

  let changeIndex = 0;
  const words = diff.map((op, index) => {
    const space = gap(diff[index - 1], op);
    if (op.op === "equal") {
      return (
        <span key={index}>
          {space}
          <Paragraphs text={op.text} />
        </span>
      );
    }
    const flipped = changeIndex++ < step;
    if (op.op === "removed") {
      if (flipped) return null;
      return (
        <span key={index}>
          {space}
          <del className="lc-removed">
            <Paragraphs text={op.text} />
          </del>
        </span>
      );
    }
    if (!flipped) return null;
    return (
      <span key={index}>
        {space}
        <ins className="lc-added">
          <Paragraphs text={op.text} />
        </ins>
      </span>
    );
  });

  return (
    <section className="map-panel law-change" aria-labelledby={`${sliderId}-h`}>
      <h3 id={`${sliderId}-h`} className="map-panel-title">
        What changed: {ipc} → {bns}
      </h3>
      <div className="lc-head">
        <span>
          <SectionChip code="IPC" number={mapping.ipc_section} /> {CODE_NAMES.IPC}
        </span>
        <span>
          <SectionChip code="BNS" number={mapping.bns_section} /> {CODE_NAMES.BNS}
        </span>
      </div>
      <input
        id={sliderId}
        className="lc-range"
        type="range"
        min={0}
        max={changes}
        step={1}
        value={step}
        aria-label={`Move from the ${ipc} text to the ${bns} text`}
        aria-valuetext={status}
        onChange={(event) => setStep(Number(event.target.value))}
      />
      <p className="lc-text" data-end={end}>
        {words}
      </p>
      <p className="lc-status" aria-live="polite">
        {status}
      </p>
      {stats && (
        <p className="map-caption">
          {stats.removed} words only in {ipc}, {stats.added} only in {bns}. Brackets, quotation-mark style and capitals
          are not counted as changes.
        </p>
      )}
    </section>
  );
}

/* ── Official texts, side by side (phone: IPC | BNS toggle) ───────────────────────────────── */
function DiffSide({ ops, side }) {
  const shown = ops.filter((op) => op.op === "equal" || op.op === (side === "IPC" ? "removed" : "added"));
  return shown.map((op, index) => {
    const space = gap(shown[index - 1], op);
    const body = <Paragraphs text={op.text} />;
    if (op.op === "removed")
      return (
        <span key={index}>
          {space}
          <del className="diff-removed">{body}</del>
        </span>
      );
    if (op.op === "added")
      return (
        <span key={index}>
          {space}
          <ins className="diff-added">{body}</ins>
        </span>
      );
    return (
      <span key={index}>
        {space}
        {body}
      </span>
    );
  });
}

function Illustrations({ blocks }) {
  const count = (blocks || []).reduce((sum, block) => sum + block.items.length, 0);
  if (count === 0) return null;
  return (
    <details className="map-illustrations">
      <summary>Illustrations ({count})</summary>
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

export function SectionText({ entry, code, section, diff, active = true, headingLevel = 4 }) {
  const Heading = headingLevel === 3 ? "h3" : "h4";
  return (
    <div className={`map-text${active ? " is-active" : ""}`}>
      <Heading className="map-text-title">
        <SectionChip code={code} number={entry?.section || section} />
        <span>{entry ? entry.title : CODE_NAMES[code]}</span>
      </Heading>
      {!entry ? (
        <p className="map-caption">The official text of this section is not stored in this tool.</p>
      ) : (
        <>
          {entry.extract_of && <p className="map-caption">Sub-section extract of section {entry.extract_of}.</p>}
          <div className="map-statute">{diff ? <DiffSide ops={diff} side={code} /> : <Paragraphs text={entry.text} />}</div>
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

export function OfficialTexts({ result }) {
  const [side, setSide] = useState("IPC");
  const { mapping, diff } = result;
  return (
    <section className="map-texts" aria-labelledby="map-texts-h">
      <div className="map-texts-head">
        <h3 id="map-texts-h" className="map-panel-title">
          Official texts
        </h3>
        <div className="map-texts-toggle">
          <CodeToggle value={side} onChange={setSide} label="Show the text of" />
        </div>
      </div>
      {diff && (
        <p className="map-caption diff-legend">
          <del className="diff-removed">Struck</del> words appear only in the IPC text;{" "}
          <ins className="diff-added">tinted</ins> words only in the BNS text.
        </p>
      )}
      <div className="map-texts-cols">
        <SectionText entry={result.ipc_text} code="IPC" section={mapping.ipc_section} diff={diff} active={side === "IPC"} />
        <SectionText entry={result.bns_text} code="BNS" section={mapping.bns_section} diff={diff} active={side === "BNS"} />
      </div>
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
                  aria-label={`${title}: search this case`}
                >
                  {title}
                </button>
              ) : (
                <span className="map-case-title">{title}</span>
              )}
              <span className="map-case-meta">
                {item.year} · IPC {item.ipc_sections.join(", ")}
              </span>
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
      {data?.rows?.length > 0 && <> This tool maps {coverageText(data.rows)}, listed below.</>}
    </StatusLine>
  );
}
