import { useEffect, useRef, useState } from "react";
import { API_BASE } from "../api.js";
import { apiError, errorState } from "../apiErrors.js";
import { parseSectionInput, useMappingAll } from "../mappingData.js";
import PageHeader from "./PageHeader.jsx";
import SaveButton from "./SaveButton.jsx";
import SectionCheck from "./SectionCheck.jsx";
import StatusLine from "./StatusLine.jsx";
import { ErrorNotice } from "./ServiceStatus.jsx";
import {
  CodeToggle,
  CollisionCaution,
  MapLine,
  LegalStatus,
  NoCases,
  MappingOverview,
  NotInTool,
  Redline,
  SectionText,
  TopCases,
  WhatChanged,
  YearChart,
} from "./MappingParts.jsx";

// IPC <-> BNS (preview D M1-M6, shape-plan 4.3). GET /mapping/detail/{code}/{section} for a lookup;
// GET /mapping/all for the overview (the empty state) and the "Not in this tool" list.

const TABS = [
  { id: "lookup", label: "Look up a section" },
  { id: "check", label: "Check a document" },
];

// ARIA tabs: Left/Right (and Home/End) move between the two tabs and select them.
function MapTabs({ tab, onChange }) {
  function onKeyDown(event) {
    const at = TABS.findIndex((t) => t.id === tab);
    const next = { ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: TABS.length - 1 }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    const target = TABS[(next + TABS.length) % TABS.length];
    onChange(target.id);
    document.getElementById(`map-tab-${target.id}`)?.focus();
  }
  return (
    <div className="map-tabs" role="tablist" aria-label="IPC ↔ BNS tools" onKeyDown={onKeyDown}>
      {TABS.map((t) => (
        <button
          key={t.id}
          id={`map-tab-${t.id}`}
          type="button"
          role="tab"
          className="map-tab"
          aria-selected={tab === t.id}
          aria-controls={`map-panel-${t.id}`}
          tabIndex={tab === t.id ? 0 : -1}
          onClick={() => onChange(t.id)}
        >
          {t.label}
        </button>
      ))}
    </div>
  );
}

function LookupSkeleton() {
  return (
    <div className="map-skeleton" aria-hidden="true">
      <span className="skeleton-bar" style={{ width: "45%", height: "1.6rem" }} />
      <span className="skeleton-bar" style={{ width: "80%" }} />
      <span className="skeleton-bar" style={{ width: "70%" }} />
      <span className="skeleton-bar" style={{ width: "60%" }} />
    </div>
  );
}

export default function MappingLookup({ onSearchCase, initialLookup = null, plain = false }) {
  const overview = useMappingAll();
  const [code, setCode] = useState("IPC");
  const [section, setSection] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [inputHint, setInputHint] = useState("");
  // A section the table does not cover (404) is not an error: a "Not in this tool" Notice.
  const [notFound, setNotFound] = useState("");
  const [result, setResult] = useState(null);
  const [last, setLast] = useState(null);
  // Did the reader choose the code (the toggle, "IPC 302", or a link that names it)? Then a number
  // both codes use gets a one-line Notice; a bare number keeps the full Caution.
  const [explicit, setExplicit] = useState(false);
  const [tab, setTab] = useState("lookup");
  const toggled = useRef(false);
  const requestRef = useRef(0);
  const resultRef = useRef(null);

  async function executeLookup(lookupCode, lookupSection) {
    const trimmed = String(lookupSection || "").trim().toUpperCase();
    const request = ++requestRef.current;
    setLast({ code: lookupCode, section: trimmed });
    setLoading(true);
    setError(null);
    setNotFound("");
    setResult(null);
    try {
      const response = await fetch(`${API_BASE}/mapping/detail/${lookupCode}/${encodeURIComponent(trimmed)}`);
      if (request !== requestRef.current) return;
      if (response.status === 404) {
        const body = await response.json().catch(() => null);
        setNotFound(body?.detail || `${lookupCode} ${trimmed} is not in this tool's mapping table.`);
        return;
      }
      if (!response.ok) throw await apiError(response, "Lookup failed");
      const data = await response.json();
      if (request !== requestRef.current) return;
      setResult(data);
    } catch (err) {
      if (request === requestRef.current) setError(errorState(err, "The lookup failed."));
    } finally {
      if (request === requestRef.current) setLoading(false);
    }
  }

  function lookUp(newCode, newSection) {
    setCode(newCode);
    setSection(String(newSection));
    setInputHint("");
    setExplicit(true);
    executeLookup(newCode, newSection);
  }

  // A section opened from elsewhere (landing box, a mapping badge, Ctrl+K): look it up on arrival,
  // and again whenever a new one is handed over while the page is open.
  const handled = useRef(null);
  useEffect(() => {
    if (!initialLookup || handled.current === initialLookup) return;
    handled.current = initialLookup;
    setTab("lookup");
    lookUp(initialLookup.code === "BNS" ? "BNS" : "IPC", initialLookup.section);
    // lookUp is recreated each render; the lookup is keyed on the initialLookup object.
  }, [initialLookup]);

  // After a lookup from the overview, bring the result into view.
  useEffect(() => {
    if (result || notFound) resultRef.current?.focus({ preventScroll: false });
  }, [result, notFound]);

  function handleSubmit(event) {
    event.preventDefault();
    const parsed = parseSectionInput(section);
    if (!parsed) {
      setInputHint(section.trim() ? "Enter a section number, such as 302, 103(1) or 304A." : "Enter a section number.");
      return;
    }
    setInputHint("");
    const nextCode = parsed.code || code;
    setCode(nextCode);
    setSection(parsed.section);
    setExplicit(Boolean(parsed.code) || toggled.current);
    executeLookup(nextCode, parsed.section);
  }

  function clear() {
    requestRef.current += 1;
    setLoading(false);
    setResult(null);
    setNotFound("");
    setError(null);
    setSection("");
    setLast(null);
  }

  const mapping = result?.mapping;
  const current = result?.query.code || code;
  const showOverview = !loading && !error && !result;
  const resultTitle = result
    ? mapping
      ? `IPC ${mapping.ipc_section} and BNS ${mapping.bns_section}`
      : `${result.query.code} ${result.query.section}`
    : notFound
      ? `${last?.code} ${last?.section}`
      : "";

  return (
    <section className="work map-page">
      <PageHeader
        title="IPC ↔ BNS"
        purpose={
          plain
            ? // U7: the public role gets the two codes spelled out on first use.
              "IPC is the Indian Penal Code, the old criminal law; BNS is the Bharatiya Nyaya Sanhita, which replaced it on 1 July 2024. Look up a section in either to see its number in the other, the official texts and what changed."
            : "Look up a section in either code: its counterpart, the official texts and what changed."
        }
      />

      <MapTabs tab={tab} onChange={setTab} />

      {/* Both panels stay mounted, so a checked document survives a look-up and the way back. */}
      <div id="map-panel-check" role="tabpanel" aria-labelledby="map-tab-check" hidden={tab !== "check"}>
        <SectionCheck
          plain={plain}
          onOpen={(openCode, openSection) => {
            setTab("lookup");
            lookUp(openCode, openSection);
          }}
        />
      </div>

      <div id="map-panel-lookup" role="tabpanel" aria-labelledby="map-tab-lookup" hidden={tab !== "lookup"}>
      {/* M1 */}
      <form className="map-lookup" onSubmit={handleSubmit} noValidate>
        <CodeToggle
          value={code}
          onChange={(next) => {
            toggled.current = true;
            setCode(next);
          }}
        />
        <label className="visually-hidden" htmlFor="map-section">
          {code} section number
        </label>
        <input
          id="map-section"
          className="map-input"
          type="text"
          inputMode="text"
          autoComplete="off"
          spellCheck={false}
          value={section}
          placeholder={code === "IPC" ? "302" : "103"}
          aria-invalid={Boolean(inputHint)}
          aria-describedby={inputHint ? "map-hint" : undefined}
          onChange={(event) => setSection(event.target.value)}
        />
        <button className="btn-app" type="submit" aria-busy={loading}>
          Look up
        </button>
        {(result || notFound) && (
          <button type="button" className="btn-quiet" onClick={clear}>
            All sections
          </button>
        )}
      </form>
      {inputHint && (
        <StatusLine level="caution" word="Check the number." className="map-hint">
          <span id="map-hint">{inputHint}</span>
        </StatusLine>
      )}

      {loading && (
        <>
          <p className="visually-hidden" role="status">
            Looking up {last?.code} {last?.section}…
          </p>
          <LookupSkeleton />
        </>
      )}

      {error && (
        <ErrorNotice error={error} what="The lookup" onRetry={last ? () => executeLookup(last.code, last.section) : undefined} />
      )}

      {(result || notFound) && (
        <h2 className="visually-hidden" tabIndex={-1} ref={resultRef}>
          {resultTitle}
        </h2>
      )}

      {notFound && <NotInTool message={notFound} data={overview.data} />}

      {result && (
        <article key={`${result.query.code}-${result.query.section}`} className="map-result">
          {/* M2 */}
          <CollisionCaution collision={result.collision} current={current} onPick={lookUp} explicit={explicit} />

          {!mapping && (
            <>
              <NotInTool message={result.not_in_table} data={overview.data} />
              {result.looked_up_text && (
                <div className="map-texts map-texts-single">
                  <SectionText
                    entry={result.looked_up_text}
                    code={result.query.code}
                    section={result.query.section}
                    headingLevel={3}
                  />
                </div>
              )}
            </>
          )}

          {mapping && (
            <>
              {/* Order: plates and map line, legal status, the redline, what changed, the cases chart, top cases. */}
              <MapLine mapping={mapping} changed={result.changed} diff={result.diff} lookedUp={current} />
              <div className="map-save">
                <SaveButton
                  target={{ kind: "mapping", ipc: mapping.ipc_section, bns: mapping.bns_section }}
                  what={`IPC ${mapping.ipc_section} and BNS ${mapping.bns_section}`}
                  label="Save mapping"
                />
              </div>
              <LegalStatus summary={result.summary} />
              <Redline result={result} />
              <WhatChanged summary={result.summary} notes={mapping.notes} />
              {result.cases?.count === 0 ? (
                <NoCases cases={result.cases} />
              ) : (
                <div className="map-grid2">
                  <YearChart cases={result.cases} />
                  <TopCases cases={result.cases} onSearchCase={onSearchCase} />
                </div>
              )}
            </>
          )}
        </article>
      )}

      {/* The empty state (and the list under "Not in this tool"): the renumbering overview. */}
      {(showOverview || notFound || (result && !mapping)) &&
        (overview.status === "ready" ? (
          <MappingOverview data={overview.data} onOpen={lookUp} highlight={last} />
        ) : overview.status === "loading" ? (
          <div className="map-skeleton" aria-hidden="true">
            <span className="skeleton-bar" style={{ width: "40%" }} />
            <span className="skeleton-bar" style={{ width: "90%", height: "5rem" }} />
          </div>
        ) : (
          <ErrorNotice error={errorState(overview.error)} what="The section overview" onRetry={overview.reload} />
        ))}
      </div>
    </section>
  );
}
