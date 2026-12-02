import { useEffect, useRef, useState } from "react";
import LoadingSpinner from "./LoadingSpinner.jsx";
import { API_BASE } from "../api.js";
import PageHeader from "./PageHeader.jsx";

const EXAMPLE_SECTIONS = ["302", "304", "96"];

const BASIS_LABELS = {
  csv_note: "mapping note",
  confirmed_extra_note: "confirmed-mapping source",
  text_comparison: "comparison of the official texts",
};

function codeName(direction) {
  return direction === "ipc" ? "IPC" : "BNS";
}

/** Text with "\n" paragraph breaks, as React nodes. */
function Paragraphs({ text }) {
  const parts = (text || "").split("\n");
  return parts.map((part, index) => (
    <span key={index}>
      {part}
      {index < parts.length - 1 && <br />}
    </span>
  ));
}

/**
 * One side of the word diff: IPC shows unchanged + removed words, BNS unchanged + added words.
 * `ops` is the backend's [{op, text}] list in reading order.
 */
function DiffSide({ ops, side }) {
  const shown = ops.filter((op) => op.op === "equal" || op.op === (side === "ipc" ? "removed" : "added"));
  return shown.map((op, index) => {
    const prev = shown[index - 1];
    const space = prev && !prev.text.endsWith("\n") && !op.text.startsWith("\n") ? " " : "";
    const body = <Paragraphs text={op.text} />;
    if (op.op === "removed") return <span key={index}>{space}<del className="diff-removed">{body}</del></span>;
    if (op.op === "added") return <span key={index}>{space}<ins className="diff-added">{body}</ins></span>;
    return <span key={index}>{space}{body}</span>;
  });
}

function Illustrations({ blocks }) {
  const count = (blocks || []).reduce((sum, block) => sum + block.items.length, 0);
  if (count === 0) return null;
  return (
    <details className="section-illustrations">
      <summary>Illustrations ({count})</summary>
      {blocks.map((block, index) => (
        <div key={index} className="section-illustration-block">
          {block.after && <p className="section-illustration-after">After: {block.after}</p>}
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

function SectionColumn({ entry, label, diff, side }) {
  if (!entry) {
    return (
      <div className="section-column">
        <h3>{label}</h3>
        <p className="lookup-message">The official text of this section is not stored in this tool.</p>
      </div>
    );
  }
  return (
    <div className="section-column">
      <h3>
        {entry.code} {entry.section}. {entry.title}
      </h3>
      {entry.extract_of && (
        <p className="section-meta">Sub-section extract of section {entry.extract_of}.</p>
      )}
      <div className="section-text">
        {diff ? <DiffSide ops={diff} side={side} /> : <Paragraphs text={entry.text} />}
      </div>
      <Illustrations blocks={entry.illustrations} />
      <p className="section-meta">
        Source:{" "}
        <a href={entry.source_url} target="_blank" rel="noreferrer">
          India Code
        </a>
        {entry.pdf_pages?.length > 0 && ` (PDF p. ${entry.pdf_pages.join(", ")})`} · retrieved {entry.retrieved_on}
        {entry.code === "IPC" && " · consolidated text as amended up to 2019"}
      </p>
    </div>
  );
}

function CollisionWarning({ collision, current, onPick }) {
  if (!collision) return null;
  const number = collision.number;
  return (
    <div className="collision-warning" role="alert">
      <p className="collision-title">
        Section {number} means different things in the two codes
      </p>
      <ul>
        <li>
          <strong>IPC {number}</strong>: {collision.IPC.title}
        </li>
        <li>
          <strong>BNS {number}</strong>: {collision.BNS.title}
        </li>
      </ul>
      <div className="collision-actions">
        <span>Which did you mean?</span>
        {["ipc", "bns"].map((direction) => (
          <button
            key={direction}
            type="button"
            className={`lookup-button lookup-button-sm${current === direction ? "" : " lookup-button-outline"}`}
            aria-pressed={current === direction}
            onClick={() => onPick(direction, number)}
          >
            {codeName(direction)} {number}
          </button>
        ))}
      </div>
    </div>
  );
}

function CasesInCollection({ cases, onSearchCase }) {
  if (!cases) {
    return (
      <section className="mapping-cases">
        <h3>Cases in this collection</h3>
        <p className="lookup-message">The judgment collection is not available on this server.</p>
      </section>
    );
  }
  const range = cases.year_range ? ` (${cases.year_range[0]}–${cases.year_range[1]})` : "";
  return (
    <section className="mapping-cases">
      <h3>Cases in this collection</h3>
      <p>
        {cases.count} of {cases.corpus_size} judgments list IPC {cases.ipc_section}
        {range}.
      </p>
      {cases.top.length > 0 && (
        <ol className="mapping-case-list">
          {cases.top.map((item) => (
            <li key={item.case_name}>
              {onSearchCase ? (
                <button
                  type="button"
                  className="mapping-case-link"
                  title={`Search: ${item.search_query}`}
                  onClick={() => onSearchCase(item)}
                >
                  {item.title}
                </button>
              ) : (
                <span>{item.title}</span>
              )}{" "}
              <span className="mapping-case-meta">
                ({item.year}; IPC {item.ipc_sections.join(", ")})
              </span>
            </li>
          ))}
        </ol>
      )}
      <p className="mapping-caption">
        Counted from the judgments&apos; IPC-section metadata. Order: {cases.order_rule}
        {!onSearchCase && " Judgment search is available to lawyers and judges."}
      </p>
    </section>
  );
}

export default function MappingLookup({ onSearchCase, initialLookup = null }) {
  const [direction, setDirection] = useState("ipc");
  const [section, setSection] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  // A section the table does not cover (404) is not an error: shown as a neutral note.
  const [notFound, setNotFound] = useState("");
  const [result, setResult] = useState(null);

  async function executeLookup(lookupSection, lookupDirection = direction) {
    const trimmed = lookupSection.trim();
    if (!trimmed) {
      setError("Enter a section number.");
      setNotFound("");
      setResult(null);
      return;
    }

    setLoading(true);
    setError("");
    setNotFound("");
    setResult(null);

    const code = codeName(lookupDirection);
    try {
      const response = await fetch(
        `${API_BASE}/mapping/detail/${code}/${encodeURIComponent(trimmed)}`
      );
      if (response.status === 404) {
        const body = await response.json().catch(() => null);
        setNotFound(body?.detail || `${code} ${trimmed} is not in this tool's mapping table.`);
        return;
      }
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(body?.detail || `Lookup failed (${response.status})`);
      }
      setResult(await response.json());
    } catch (err) {
      setError(err.message || "Something went wrong.");
    } finally {
      setLoading(false);
    }
  }

  // A section opened from the landing page's "Try a section number" box: look it up once on arrival.
  const initialDone = useRef(false);
  useEffect(() => {
    if (!initialLookup || initialDone.current) return;
    initialDone.current = true;
    lookUp(initialLookup.code === "BNS" ? "bns" : "ipc", initialLookup.section);
  }, [initialLookup]);

  function handleLookup(event) {
    event.preventDefault();
    executeLookup(section, direction);
  }

  function lookUp(newDirection, newSection) {
    setDirection(newDirection);
    setSection(newSection);
    executeLookup(newSection, newDirection);
  }

  const mappingRow = result?.mapping;
  const currentDirection = result?.query.code === "BNS" ? "bns" : "ipc";

  return (
    <section className="lookup-page">
      <PageHeader
        title="IPC ↔ BNS"
        purpose="Look up the corresponding section under the Bharatiya Nyaya Sanhita (BNS) or Indian Penal Code (IPC), with the official text of both side by side."
      />

      <form className="lookup-form" onSubmit={handleLookup}>
        <div className="form-card lookup-controls">
          <label className="lookup-field">
            <span className="lookup-label">Direction</span>
            <select
              className="lookup-select"
              value={direction}
              onChange={(event) => setDirection(event.target.value)}
            >
              <option value="ipc">IPC → BNS</option>
              <option value="bns">BNS → IPC</option>
            </select>
          </label>

          <label className="lookup-field lookup-field-grow">
            <span className="lookup-label">
              {direction === "ipc" ? "IPC section" : "BNS section"}
            </span>
            <input
              className="lookup-input"
              type="text"
              value={section}
              onChange={(event) => setSection(event.target.value)}
              placeholder={direction === "ipc" ? "e.g. 302" : "e.g. 101"}
            />
          </label>

          <button className="lookup-button" type="submit" disabled={loading}>
            {loading ? (
              <>
                <span className="button-spinner" aria-hidden="true" />
                Looking up…
              </>
            ) : (
              "Look up"
            )}
          </button>
        </div>

        {!loading && !result && (
          <div className="query-chips-group">
            <span className="query-chips-label">Example sections</span>
            <div className="query-chips">
              {EXAMPLE_SECTIONS.map((sec) => (
                <button
                  key={sec}
                  type="button"
                  className="query-chip"
                  onClick={() => lookUp("ipc", sec)}
                >
                  Section {sec}
                </button>
              ))}
            </div>
          </div>
        )}
      </form>

      {loading && <LoadingSpinner label="Retrieving section mapping…" />}

      {error && <p className="lookup-message lookup-error">{error}</p>}

      {notFound && <p className="lookup-message lookup-not-found">{notFound}</p>}

      {result && (
        <article
          key={`${result.query.code}-${result.query.section}`}
          className="lookup-result lookup-result-enter"
        >
          <CollisionWarning collision={result.collision} current={currentDirection} onPick={lookUp} />

          {!mappingRow && (
            <>
              <p className="lookup-message lookup-not-found">{result.not_in_table}</p>
              {result.looked_up_text && (
                <SectionColumn
                  entry={result.looked_up_text}
                  label={`${result.query.code} ${result.query.section}`}
                />
              )}
            </>
          )}

          {mappingRow && (
            <>
              <h2>
                IPC {mappingRow.ipc_section} → BNS {mappingRow.bns_section}: {mappingRow.title}
              </h2>

              <div className="mapping-change">
                {result.changed !== null && (
                  <span className={`bns-badge${result.changed ? " bns-badge-changed" : ""}`}>
                    {result.changed ? "changed" : "unchanged"}
                  </span>
                )}
                {result.summary && (
                  <p className="mapping-summary">
                    <strong>What changed:</strong> {result.summary.summary}
                    <span className="mapping-caption">
                      {" "}
                      Based on: {result.summary.based_on.map((b) => BASIS_LABELS[b] || b).join(" and ")}.
                    </span>
                  </p>
                )}
              </div>
              {mappingRow.notes && <p className="lookup-notes">{mappingRow.notes}</p>}

              {result.diff && (
                <p className="mapping-caption diff-legend">
                  <del className="diff-removed">Removed</del> words appear only in the IPC text;{" "}
                  <ins className="diff-added">added</ins> words only in the BNS text. Brackets,
                  quotation-mark style and capitals are not counted as changes.
                </p>
              )}
              <div className="section-compare">
                <SectionColumn
                  entry={result.ipc_text}
                  label={`IPC ${mappingRow.ipc_section}`}
                  diff={result.diff}
                  side="ipc"
                />
                <SectionColumn
                  entry={result.bns_text}
                  label={`BNS ${mappingRow.bns_section}`}
                  diff={result.diff}
                  side="bns"
                />
              </div>

              <CasesInCollection cases={result.cases} onSearchCase={onSearchCase} />
            </>
          )}
        </article>
      )}
    </section>
  );
}
