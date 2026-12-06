import { useEffect, useRef, useState } from "react";
import { authFetch, API_BASE } from "../api";
import { apiError, errorState } from "../apiErrors.js";
import { CORPUS } from "../evidence.js";
import { reportResponses, useService } from "../serviceState.js";
import { isSpeechSynthesisSupported, speakText, stopSpeaking } from "../utils/speech.js";
import { splitCaseName } from "../utils/caseName.js";
import { SearchMethodEvidence } from "./EvidenceVisuals.jsx";
import Icon from "./Icon.jsx";
import MarkdownText from "./MarkdownText.jsx";
import PageHeader from "./PageHeader.jsx";
import Popover from "./Popover.jsx";
import { ResultAction, ResultRow, SectionBadges, SkeletonRows, TranslationNotice } from "./ResultParts.jsx";
import { sectionsKey, typedWords } from "../utils/resultWords.js";
import { ErrorNotice, SavedNote, ServiceChip } from "./ServiceStatus.jsx";
import StatusLine from "./StatusLine.jsx";
import { docIdOfChunk, readerLinkFor } from "../utils/readerLink.js";
import SaveButton from "./SaveButton.jsx";

const SEARCH_RESULT_LIMIT = 15;
const MAX_COMPARE = 3;

// Empty state (shape-plan 2.5): three example queries plus a BNS one that shows off translation.
const EXAMPLE_QUERIES = [
  "Sudden provocation reducing murder to culpable homicide",
  "Right of private defence exceeding reasonable force",
  "Common intention under Section 34",
];
const BNS_EXAMPLE = "BNS 103 sudden fight";

const RELEVANCE_STRENGTH = { "Strong match": 3, "Moderate match": 2, "Weak match": 1 };

function deduplicateByCaseName(results) {
  const seen = new Map();
  const deduped = [];
  for (const result of results) {
    const key = result.case_name;
    if (!key) continue;
    if (!seen.has(key)) {
      seen.set(key, deduped.length);
      deduped.push({ ...result });
    } else {
      const idx = seen.get(key);
      if ((RELEVANCE_STRENGTH[result.relevance_label] ?? 0) > (RELEVANCE_STRENGTH[deduped[idx].relevance_label] ?? 0)) {
        deduped[idx] = { ...result };
      }
    }
  }
  return deduped;
}

/** Single-key shortcuts act only when focus is not in a text field (or a popover). */
function isTypingTarget(target) {
  if (!(target instanceof Element)) return false;
  if (target.closest("[role='dialog']")) return true;
  return target.isContentEditable || Boolean(target.closest("input, textarea, select"));
}

const SHORTCUTS = [
  ["/", "Focus the search field"],
  ["↑ ↓", "Move between results"],
  ["Enter", "Show more or less of a result's text"],
  ["c", "Add or remove the result from Compare (judges)"],
];

function sectionFromQuery(query) {
  const match = /section\s+(\S+)\s+IPC\s*$/i.exec(query || "");
  return match ? match[1] : null;
}

const ICONS = {
  person: <path d="M16 7.5a4 4 0 1 1-8 0 4 4 0 0 1 8 0zM5 20a7 7 0 0 1 14 0" />,
  file: <path d="M8 12h8M8 16h5M6.5 3.5h7l5 5v11a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1v-15a1 1 0 0 1 1-1z" />,
  plus: <path d="M12 5v14M5 12h14" />,
  check: <path d="M5 12.5 10 17.5 19 7" />,
  speaker: <path d="M11 5 6 9H3v6h3l5 4zM15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13" />,
  stop: <rect x="6.5" y="6.5" width="11" height="11" rx="1.5" />,
};

function ActionIcon({ name }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      {ICONS[name]}
    </svg>
  );
}

export default function SearchPage({
  auth,
  onCompare,
  onFindCounterArguments,
  onNavigate,
  onOpenSection,
  query: queryProp,
  setQuery: setQueryProp,
  results: resultsProp,
  setResults: setResultsProp,
  hasSearched: hasSearchedProp,
  setHasSearched: setHasSearchedProp,
  focusCase = null,
  onClearFocus,
  runRequest = null,
}) {
  const [localQuery, setLocalQuery] = useState("");
  const [localResults, setLocalResults] = useState([]);
  const [localHasSearched, setLocalHasSearched] = useState(false);
  const query = queryProp !== undefined ? queryProp : localQuery;
  const setQuery = setQueryProp || setLocalQuery;
  const results = resultsProp !== undefined ? resultsProp : localResults;
  const setResults = setResultsProp || setLocalResults;
  const hasSearched = hasSearchedProp !== undefined ? hasSearchedProp : localHasSearched;
  const setHasSearched = setHasSearchedProp || setLocalHasSearched;

  const report = useService();
  const [loading, setLoading] = useState(false);
  const [lastQuery, setLastQuery] = useState("");
  const [translations, setTranslations] = useState([]);
  const [error, setError] = useState(null);
  const [inputHint, setInputHint] = useState("");
  const [selectedCases, setSelectedCases] = useState([]);
  const [caseFileCases, setCaseFileCases] = useState([]);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState(null);
  const [clientSummaries, setClientSummaries] = useState({}); // { [case_name]: { loading, error, summary, expanded } }
  const [activeSpeakingCase, setActiveSpeakingCase] = useState(null);
  const [expandedRows, setExpandedRows] = useState({});
  // Filter only: results stay in relevance (BM25) order, and labels follow that score.
  const [strongOnly, setStrongOnly] = useState(false);

  const inputRef = useRef(null);
  const listRef = useRef(null);
  const requestRef = useRef(0);
  const abortRef = useRef(null);

  const isJudge = auth?.role === "judge";
  const isLawyerOrJudge = auth?.role === "lawyer" || auth?.role === "judge";

  useEffect(() => {
    if (!focusCase) inputRef.current?.focus({ preventScroll: true });
    return () => {
      stopSpeaking();
      abortRef.current?.abort();
    };
    // Focus once on load; the focused-case flow moves focus to its row instead.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // A case opened from the mapping page: run its query once, then highlight it in the results.
  const focusRun = useRef(null);
  useEffect(() => {
    if (focusCase?.query && focusRun.current !== focusCase) {
      focusRun.current = focusCase;
      executeSearch(focusCase.query);
    }
    // executeSearch is recreated every render; the run is keyed on the focusCase object.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusCase]);

  // A query handed over from Ctrl+K ({ query }): put it in the field and run it once.
  const runDone = useRef(null);
  useEffect(() => {
    if (!runRequest?.query || runDone.current === runRequest) return;
    runDone.current = runRequest;
    setQuery(runRequest.query);
    executeSearch(runRequest.query);
    // executeSearch is recreated every render; the run is keyed on the runRequest object.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runRequest]);

  // Scroll to and focus the opened case once its results are in.
  useEffect(() => {
    if (!focusCase || loading || !hasSearched) return;
    const row = listRef.current?.querySelector(`[data-case="${CSS.escape(focusCase.caseName)}"]`);
    if (row) {
      row.scrollIntoView({ block: "center", behavior: "smooth" });
      row.focus({ preventScroll: true });
    }
  }, [focusCase, loading, hasSearched]);

  // Keyboard (shape-plan 4.1): "/" focuses search, ↑/↓ move between results, "c" toggles Compare.
  // Never while typing in a field or inside a popover.
  useEffect(() => {
    function onKey(event) {
      if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || isTypingTarget(event.target)) return;
      // Hidden under the judgment reader (App keeps this page mounted): leave the keys to the reader.
      if (inputRef.current && !inputRef.current.offsetParent) return;
      if (event.key === "/") {
        event.preventDefault();
        inputRef.current?.focus();
        inputRef.current?.select();
        return;
      }
      const list = listRef.current;
      if (!list) return;
      const rows = [...list.querySelectorAll(":scope > .result-row")];
      const current = event.target instanceof Element ? event.target.closest(".result-row") : null;
      const index = current ? rows.indexOf(current) : -1;
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        if (index === -1 && !list.contains(event.target)) return;
        event.preventDefault();
        const next = event.key === "ArrowDown" ? Math.min(rows.length - 1, index + 1) : Math.max(0, index - 1);
        rows[next]?.focus();
        rows[next]?.scrollIntoView({ block: "nearest" });
      } else if ((event.key === "c" || event.key === "C") && isJudge && current) {
        event.preventDefault();
        toggleCaseSelection(current.dataset.case);
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  });

  function handleTogglePlayClientSummary(caseName, summaryText) {
    if (!isSpeechSynthesisSupported()) return;
    if (activeSpeakingCase === caseName) {
      stopSpeaking();
      setActiveSpeakingCase(null);
    } else {
      setActiveSpeakingCase(caseName);
      speakText(summaryText, () => setActiveSpeakingCase(caseName), () => setActiveSpeakingCase(null));
    }
  }

  function patchSummary(caseName, patch) {
    setClientSummaries((prev) => ({ ...prev, [caseName]: { ...prev[caseName], ...patch } }));
  }

  async function fetchClientSummary(caseName) {
    patchSummary(caseName, { loading: true, error: null, summary: "", expanded: true });
    try {
      const res = await authFetch(`${API_BASE}/documents/client-summary`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ case_name: caseName }),
      });
      if (!res.ok) throw await apiError(res, "Client summary failed");
      const data = await res.json();
      reportResponses(report, data);
      patchSummary(caseName, {
        loading: false,
        summary: data.client_summary || "",
        answer_source: data.answer_source,
        cached_at: data.cached_at,
      });
    } catch (err) {
      const state = errorState(err, "Failed to load client summary.");
      if (state.busy) report("busy");
      patchSummary(caseName, { loading: false, error: state });
    }
  }

  function toggleClientSummary(caseName) {
    const current = clientSummaries[caseName];
    if (current?.expanded) {
      if (activeSpeakingCase === caseName) {
        stopSpeaking();
        setActiveSpeakingCase(null);
      }
      patchSummary(caseName, { expanded: false });
    } else if (current?.summary) {
      patchSummary(caseName, { expanded: true });
    } else {
      fetchClientSummary(caseName);
    }
  }

  function toggleCaseSelection(caseName) {
    setSelectedCases((prev) => {
      if (prev.includes(caseName)) return prev.filter((n) => n !== caseName);
      if (prev.length >= MAX_COMPARE) return prev;
      return [...prev, caseName];
    });
  }

  function toggleCaseFileSelection(caseName) {
    setCaseFileCases((prev) => (prev.includes(caseName) ? prev.filter((n) => n !== caseName) : [...prev, caseName]));
  }

  async function handleExportCaseFile() {
    if (caseFileCases.length === 0 || exporting) return;
    setExporting(true);
    setExportError(null);
    try {
      const response = await authFetch(`${API_BASE}/documents/export-case-file`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ case_names: caseFileCases }),
      });
      if (!response.ok) throw await apiError(response, "Export failed");
      const blob = await response.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "case_file_export.docx";
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      const state = errorState(err, "Failed to export case file.");
      if (state.busy) report("busy");
      setExportError(state);
    } finally {
      setExporting(false);
    }
  }

  async function executeSearch(searchQuery) {
    const trimmed = searchQuery.trim();
    if (!trimmed) {
      setInputHint("Type a few words, a case name or a section number to search.");
      inputRef.current?.focus();
      return;
    }
    // Loading never blocks the input: a new search replaces the one in flight.
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    const requestId = ++requestRef.current;

    setInputHint("");
    setLoading(true);
    setError(null);
    setLastQuery(trimmed);
    setResults([]);
    setTranslations([]);
    setExpandedRows({});
    setStrongOnly(false);

    // BNS -> IPC translation note, fetched alongside the search; a failure here never blocks results.
    authFetch(`${API_BASE}/translate?${new URLSearchParams({ q: trimmed })}`, { signal: controller.signal })
      .then((res) => (res.ok ? res.json() : null))
      .then((body) => {
        if (requestId === requestRef.current) setTranslations(Array.isArray(body?.translations) ? body.translations : []);
      })
      .catch(() => {});

    try {
      const params = new URLSearchParams({ q: trimmed, n_results: String(SEARCH_RESULT_LIMIT) });
      const response = await authFetch(`${API_BASE}/search?${params}`, { signal: controller.signal });
      if (!response.ok) throw await apiError(response, "Search failed");
      const data = await response.json();
      if (requestId !== requestRef.current) return;
      setResults(deduplicateByCaseName(Array.isArray(data) ? data : []));
      setHasSearched(true);
    } catch (err) {
      if (err?.name === "AbortError" || requestId !== requestRef.current) return;
      setError(errorState(err));
      setHasSearched(false);
    } finally {
      if (requestId === requestRef.current) setLoading(false);
    }
  }

  function handleSearch(event) {
    event.preventDefault();
    if (focusCase) onClearFocus?.();
    executeSearch(query);
  }

  function runExample(example) {
    if (focusCase) onClearFocus?.();
    setQuery(example);
    executeSearch(example);
  }

  const strongCount = results.filter((r) => r.relevance_label === "Strong match").length;
  const visibleResults = strongOnly ? results.filter((r) => r.relevance_label === "Strong match") : results;
  // Every result scored about the same: the meter and the strong-only filter would say nothing.
  const allStrong = results.length > 1 && strongCount === results.length;
  const matchWords = typedWords(lastQuery || query);
  // Every row cites the same sections: show them once above the list, not on each row.
  const sharedSections = results.length > 1 && new Set(results.map(sectionsKey)).size === 1 && sectionsKey(results[0]) !== "";
  const showEmpty = !loading && !error && !hasSearched;
  const showResults = !loading && !error && hasSearched;
  const focusSection = sectionFromQuery(focusCase?.query);
  const dockOpen = (isLawyerOrJudge && caseFileCases.length >= 1) || (isJudge && selectedCases.length >= 1);

  return (
    <section className={`work search-page${dockOpen ? " has-dock" : ""}`}>
      <PageHeader title="Search judgments" purpose="Find precedent by facts, issues or section numbers." aside={<ServiceChip />} />

      <form className="search-form" role="search" onSubmit={handleSearch}>
        <label className="visually-hidden" htmlFor="search-query">
          Search query
        </label>
        <input
          id="search-query"
          ref={inputRef}
          className="search-input"
          type="search"
          value={query}
          autoComplete="off"
          aria-describedby={inputHint ? "search-hint" : undefined}
          onChange={(event) => {
            setQuery(event.target.value);
            if (inputHint) setInputHint("");
          }}
          placeholder="e.g. sudden provocation reducing murder to culpable homicide"
        />
        <button className="btn-app" type="submit" aria-busy={loading}>
          {loading ? "Searching…" : "Search"}
        </button>
      </form>
      {inputHint && (
        <p id="search-hint" className="search-hint">
          {inputHint}
        </p>
      )}

      {showEmpty && (
        <div className="search-empty">
          <p className="search-empty-label">Try an example</p>
          <ul className="example-list">
            {EXAMPLE_QUERIES.map((example) => (
              <li key={example}>
                <button type="button" className="example-query" onClick={() => runExample(example)}>
                  {example}
                </button>
              </li>
            ))}
          </ul>
          <p className="search-empty-bns">
            Or try a BNS section, e.g.{" "}
            <button type="button" className="example-query example-query-inline" onClick={() => runExample(BNS_EXAMPLE)}>
              {BNS_EXAMPLE}
            </button>
            . {CORPUS.citesIpc} BNS numbers are searched as their IPC numbers.
          </p>
        </div>
      )}

      {!error && <TranslationNotice translations={translations} onNavigate={onNavigate} />}

      {loading && (
        <div className="search-loading">
          <p className="wait-line" role="status">
            Searching {CORPUS.judgments} judgments…
          </p>
          <SkeletonRows count={3} />
        </div>
      )}

      {error && (
        <ErrorNotice error={error} what="Search" onRetry={() => executeSearch(lastQuery || query)} />
      )}

      {showResults && focusCase && (
        <StatusLine level="info">
          {results.some((r) => r.case_name === focusCase.caseName)
            ? `Opened from IPC ↔ BNS: ${splitCaseName(focusCase.caseName).title} is highlighted below.`
            : `${splitCaseName(focusCase.caseName).title} is not among the top ${results.length} results for this query (search ranks the judgment text, not case titles).`}
        </StatusLine>
      )}

      {showResults && results.length === 0 && (
        <div className="no-results" role="status">
          <p className="no-results-title">No judgment in the collection uses these words.</p>
          <ul>
            <li>Check the spelling, or use fewer, plainer words.</li>
            <li>Try the IPC section number, e.g. &ldquo;IPC 304 sudden fight&rdquo;.</li>
            <li>
              The collection covers {CORPUS.judgments} {CORPUS.court} judgments on {CORPUS.sections}.{" "}
              {onNavigate && (
                <button type="button" className="text-link" onClick={() => onNavigate("how-it-works")}>
                  What this collection covers
                </button>
              )}
            </li>
          </ul>
        </div>
      )}

      {showResults && results.length > 0 && (
        <>
          <div className="results-line">
            <p>
              {results.length} {results.length === 1 ? "judgment" : "judgments"} · ranked by keyword match
              {!allStrong && " · strength is relative to the best match"}
            </p>
          </div>
          {/* One quiet line of info links. */}
          <div className="results-info">
            <Popover
              title="Keyword search did at least as well"
              triggerClassName="info-trigger info-trigger-quiet"
              mountOnOpen
              triggerContent={
                <>
                  <Icon name="info" />
                  Why this search method?
                </>
              }
            >
              <SearchMethodEvidence onNavigate={onNavigate} />
            </Popover>
            {!allStrong && (
              <Popover
                title="What the match labels mean"
                triggerClassName="info-trigger info-trigger-quiet info-trigger-plain"
                triggerContent="What the match labels mean"
              >
                <p>
                  <strong>Strong</strong>: scored at least 85% of the best match for this query.{" "}
                  <strong>Moderate</strong>: at least 60%. <strong>Weak</strong>: below that.
                </p>
                <p>
                  The labels compare these results with each other, not with a fixed standard. The first result is
                  always Strong, even for a query the collection doesn&apos;t cover.
                </p>
                <p className="ev-caveat">They are a reading aid, not a tested measure of relevance.</p>
              </Popover>
            )}
            <Popover
              title="Keyboard shortcuts"
              className="hide-on-touch"
              triggerClassName="info-trigger info-trigger-quiet info-trigger-plain"
              triggerContent="Keyboard shortcuts"
            >
              <p>These work when the cursor is not in a text field.</p>
              <dl className="shortcut-list">
                {SHORTCUTS.filter(([key]) => key !== "c" || isJudge).map(([key, text]) => (
                  <div key={key}>
                    <dt>
                      <kbd>{key}</kbd>
                    </dt>
                    <dd>{text}</dd>
                  </div>
                ))}
              </dl>
            </Popover>
          </div>
          {!allStrong && (
          <div className="results-tools">
            <button
              type="button"
              className="filter-toggle"
              aria-pressed={strongOnly}
              onClick={() => setStrongOnly((value) => !value)}
            >
              <span className="filter-box" aria-hidden="true">
                {strongOnly && <Icon name="check" />}
              </span>
              Strong matches only ({strongCount})
            </button>
            {strongOnly && strongCount < results.length && (
              <span className="results-count" role="status">
                Showing {strongCount} of {results.length}
              </span>
            )}
          </div>
          )}

          {allStrong && (
            <StatusLine level="notice">
              These results scored close together, so their order is approximate.
            </StatusLine>
          )}

          {sharedSections && (
            <div className="results-shared">
              <span className="results-shared-label">Every result cites</span>
              <SectionBadges
                equivalents={results[0].bns_equivalents}
                ipcSections={results[0].ipc_sections}
                onOpenSection={onOpenSection}
              />
            </div>
          )}

          <h2 className="visually-hidden">Results</h2>
          <ol className="result-list" ref={listRef}>
            {visibleResults.map((result) => {
              const name = result.case_name;
              const isSelected = selectedCases.includes(name);
              const isAtCap = selectedCases.length >= MAX_COMPARE && !isSelected;
              const isInCaseFile = caseFileCases.includes(name);
              const summary = clientSummaries[name];
              const isFocus = focusCase?.caseName === name;
              return (
                <ResultRow
                  key={name}
                  result={result}
                  meter={allStrong ? null : result.relevance_label}
                  matchWords={matchWords}
                  hideBadges={sharedSections}
                  className={`${isSelected ? "is-selected" : ""}${isFocus ? " is-focus" : ""}`}
                  flag={isFocus ? `Opened from IPC ↔ BNS${focusSection ? `: IPC ${focusSection}` : ""}` : null}
                  expanded={Boolean(expandedRows[name])}
                  onToggleExpand={() => setExpandedRows((prev) => ({ ...prev, [name]: !prev[name] }))}
                  onOpenSection={onOpenSection}
                  readerHref={readerLinkFor({ chunkId: result.chunk_id, caseName: name })}
                  actions={
                    isLawyerOrJudge && (
                      <>
                        <ResultAction
                          icon={<ActionIcon name="person" />}
                          aria-expanded={Boolean(summary?.expanded)}
                          onClick={() => toggleClientSummary(name)}
                        >
                          {summary?.expanded ? "Hide client summary" : "Client summary"}
                        </ResultAction>
                        <ResultAction
                          icon={<ActionIcon name={isInCaseFile ? "check" : "file"} />}
                          aria-pressed={isInCaseFile}
                          onClick={() => toggleCaseFileSelection(name)}
                        >
                          {isInCaseFile ? "In case file" : "Add to case file"}
                        </ResultAction>
                        {docIdOfChunk(result.chunk_id) && (
                          <SaveButton target={{ kind: "judgment", docId: docIdOfChunk(result.chunk_id) }} what="this judgment" />
                        )}
                        {isJudge && (
                          <ResultAction
                            icon={<ActionIcon name={isSelected ? "check" : "plus"} />}
                            aria-pressed={isSelected}
                            disabled={isAtCap}
                            title={isAtCap ? `Compare takes at most ${MAX_COMPARE} cases` : undefined}
                            onClick={() => toggleCaseSelection(name)}
                          >
                            {isSelected ? "In Compare" : "Compare"}
                          </ResultAction>
                        )}
                      </>
                    )
                  }
                >
                  {summary?.expanded && (
                    <div className="inline-region" role="region" aria-label={`Client summary: ${splitCaseName(name).title}`}>
                      <div className="inline-region-head">
                        <h4>Client summary</h4>
                        {isSpeechSynthesisSupported() && summary.summary && (
                          <ResultAction
                            icon={<ActionIcon name={activeSpeakingCase === name ? "stop" : "speaker"} />}
                            aria-pressed={activeSpeakingCase === name}
                            onClick={() => handleTogglePlayClientSummary(name, summary.summary)}
                          >
                            {activeSpeakingCase === name ? "Stop reading" : "Read aloud for client"}
                          </ResultAction>
                        )}
                      </div>
                      {summary.loading && (
                        <p className="wait-line" role="status">
                          Writing a plain-language summary…
                        </p>
                      )}
                      {summary.error && (
                        <ErrorNotice error={summary.error} what="The summary" onRetry={() => fetchClientSummary(name)} />
                      )}
                      {!summary.loading && !summary.error && summary.summary && (
                        <>
                          <SavedNote response={summary} what="summary" />
                          <MarkdownText className="inline-region-text" text={summary.summary} />
                          <StatusLine level="info">Plain-language summary, written by AI. Check it before sharing.</StatusLine>
                        </>
                      )}
                    </div>
                  )}
                </ResultRow>
              );
            })}
          </ol>
        </>
      )}

      {dockOpen && (
        <div className="selection-dock" role="region" aria-label="Selected cases">
          {isJudge && selectedCases.length >= 1 && (
            <div className="dock-row">
              <p className="dock-label" aria-live="polite">
                Compare: {selectedCases.length} of {MAX_COMPARE} selected
                {selectedCases.length < 2 && <span className="dock-hint"> · pick at least 2</span>}
              </p>
              <div className="dock-actions">
                <button type="button" className="btn-app btn-sm" disabled={selectedCases.length < 2} onClick={() => onCompare(selectedCases)}>
                  Compare {selectedCases.length}
                </button>
                <button type="button" className="btn-quiet btn-sm" onClick={() => setSelectedCases([])}>
                  Clear
                </button>
              </div>
            </div>
          )}
          {isLawyerOrJudge && caseFileCases.length >= 1 && (
            <div className="dock-row">
              <p className="dock-label" aria-live="polite">
                Case file: {caseFileCases.length} {caseFileCases.length === 1 ? "case" : "cases"}
              </p>
              <div className="dock-actions">
                <button
                  type="button"
                  className="btn-quiet btn-sm"
                  disabled={exporting}
                  onClick={() => onFindCounterArguments?.(caseFileCases)}
                >
                  Find counter-arguments
                </button>
                <button type="button" className="btn-app btn-sm" disabled={exporting} aria-busy={exporting} onClick={handleExportCaseFile}>
                  {exporting ? "Preparing file…" : `Export ${caseFileCases.length} (.docx)`}
                </button>
                <button
                  type="button"
                  className="btn-quiet btn-sm"
                  disabled={exporting}
                  onClick={() => {
                    setCaseFileCases([]);
                    setExportError(null);
                  }}
                >
                  Clear
                </button>
              </div>
              {exportError && <ErrorNotice error={exportError} what="The export" onRetry={handleExportCaseFile} />}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
