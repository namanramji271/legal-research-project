import { useState } from "react";
import LoadingSpinner from "./LoadingSpinner.jsx";

const API_BASE = "http://localhost:8000";

const EXAMPLE_SECTIONS = ["302", "304", "96"];

export default function MappingLookup() {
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

    const path =
      lookupDirection === "ipc"
        ? `/mapping/ipc/${encodeURIComponent(trimmed)}`
        : `/mapping/bns/${encodeURIComponent(trimmed)}`;

    try {
      const response = await fetch(`${API_BASE}${path}`);
      if (response.status === 404) {
        const body = await response.json().catch(() => null);
        const code = lookupDirection === "ipc" ? "IPC" : "BNS";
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

  function handleLookup(event) {
    event.preventDefault();
    executeLookup(section, direction);
  }

  function handleChipClick(exampleSection) {
    setDirection("ipc");
    setSection(exampleSection);
    executeLookup(exampleSection, "ipc");
  }

  return (
    <section className="lookup-page">
      <h1>IPC–BNS mapping</h1>
      <p className="lookup-lead">
        Look up the corresponding section under the Bharatiya Nyaya Sanhita (BNS)
        or Indian Penal Code (IPC).
      </p>

      <p className="corpus-scope-note">
        Corpus scope: 481 Supreme Court judgments (pre-BNS) · Murder &amp; Culpable Homicide (IPC 299–304) · Private Defence (IPC 96–106)
      </p>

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
                  onClick={() => handleChipClick(sec)}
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
          key={`${result.ipc_section}-${result.bns_section}`}
          className="lookup-result lookup-result-enter"
        >
          <h2>{result.title}</h2>
          <dl className="lookup-details">
            <div>
              <dt>IPC section</dt>
              <dd>{result.ipc_section}</dd>
            </div>
            <div>
              <dt>BNS section</dt>
              <dd>{result.bns_section}</dd>
            </div>
          </dl>
          {result.notes && <p className="lookup-notes">{result.notes}</p>}
        </article>
      )}
    </section>
  );
}
