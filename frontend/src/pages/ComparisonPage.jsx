import { useCallback, useEffect, useState } from "react";
import { API_BASE, authFetch } from "../api";
import { apiError, errorState } from "../apiErrors.js";
import { reportResponses, useService } from "../serviceState.js";
import CaseSummary, { SummaryBody } from "../components/CaseSummary.jsx";
import CitationCheck from "../components/CitationCheck.jsx";
import PageHeader from "../components/PageHeader.jsx";
import { ReaderLink, ResultAction, SectionBadges } from "../components/ResultParts.jsx";
import { ErrorNotice, SavedNote, ServiceChip } from "../components/ServiceStatus.jsx";
import StatusLine from "../components/StatusLine.jsx";
import { splitCaseName } from "../utils/caseName.js";
import { isSpeechSynthesisSupported, speakText, stopSpeaking } from "../utils/speech.js";
import { readerLinkFor } from "../utils/readerLink.js";

const NOT_STATED = "Not stated in the summary";

/**
 * Rows of the comparison: the section labels the backend actually returned in `summary_sections`
 * (documents.py CASE_SUMMARY_LABELS: Facts, Issue, Held, Sections applied, Outcome), in the order
 * they first appear. A case without that label gets "Not stated in the summary".
 */
function sectionLabels(results) {
  const labels = [];
  for (const item of results) {
    for (const section of item.summary_sections || []) {
      if (section?.label && !labels.includes(section.label)) labels.push(section.label);
    }
  }
  return labels;
}

function sectionBody(item, label) {
  const found = (item.summary_sections || []).find((s) => s.label === label);
  const body = found?.body?.trim();
  return body || null;
}

function hasSections(item) {
  return Array.isArray(item.summary_sections) && item.summary_sections.length > 0;
}

const SPEAKER = (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
    <path d="M11 5 6 9H3v6h3l5 4zM15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13" />
  </svg>
);
const STOP = (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true" focusable="false">
    <rect x="6.5" y="6.5" width="11" height="11" rx="1.5" />
  </svg>
);
const COPY = (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
    <rect x="8.5" y="8.5" width="11" height="11" rx="1.5" />
    <path d="M15.5 8.5v-3a1 1 0 0 0-1-1h-9a1 1 0 0 0-1 1v9a1 1 0 0 0 1 1h3" />
  </svg>
);

/** The case at the head of a column: name, court · year · citation, badges, read aloud. */
function CaseHead({ item, speaking, onListen, onOpenSection }) {
  const { title, cite } = splitCaseName(item.case_name);
  return (
    <div className="compare-head">
      <h2 className="compare-case" title={item.case_name}>
        {title}
      </h2>
      <p className="result-meta">
        {item.court && <span>{item.court}</span>}
        {item.year && <span>{item.year}</span>}
        {cite && <span>{cite}</span>}
      </p>
      <SectionBadges equivalents={item.bns_equivalents} ipcSections={item.ipc_sections} onOpenSection={onOpenSection} />
      <ReaderLink href={readerLinkFor({ caseName: item.case_name })} aria-label={`Read the judgment: ${title}`} />
      {isSpeechSynthesisSupported() && item.summary && (
        <ResultAction icon={speaking ? STOP : SPEAKER} aria-pressed={speaking} onClick={onListen}>
          {speaking ? "Stop reading" : "Read summary aloud"}
        </ResultAction>
      )}
    </div>
  );
}

/** Saved note, truncation note and the citation check for one case's summary. */
function CaseChecks({ item }) {
  return (
    <>
      <SavedNote response={item} what="summary" />
      <CitationCheck check={item} sourceLabel="Quoted inside this judgment" notFoundText="Not found in this judgment's text." />
      {item.source_truncated && (
        <StatusLine level="info">Summary based on the first 20,000 characters of the judgment.</StatusLine>
      )}
      {!item.summary && <StatusLine level="info">No summary available.</StatusLine>}
    </>
  );
}

/** Sentencing & evidentiary patterns (v1 labels, IPC 302 only): a flat ruled list. */
function ThemeStats({ stats, caseNames }) {
  const { total_labeled_cases: total, untagged_case_count: untagged, theme_counts: counts, selected_case_themes: selected } = stats;
  const perTheme = {};
  for (const name of caseNames) for (const theme of selected?.[name] ?? []) perTheme[theme] = (perTheme[theme] ?? 0) + 1;
  const entries = Object.entries(counts ?? {}).sort(([, a], [, b]) => b - a);
  if (entries.length === 0) return null;
  return (
    <section className="compare-block" aria-labelledby="themes-h">
      <h2 id="themes-h" className="block-title">
        Sentencing and evidentiary patterns
      </h2>
      <StatusLine level="info">
        Across {total} labelled IPC 302 judgments from the earlier v1 collection (48 ILDC cases), not the 481 used for
        search.
      </StatusLine>
      <ul className="theme-list">
        {entries.map(([theme, count]) => (
          <li key={theme} className={perTheme[theme] >= 2 ? "is-shared" : ""}>
            <span className="theme-name">{theme}</span>
            <span className="theme-count">
              {count} of {total} ({Math.round((count / total) * 100)}%)
            </span>
            {perTheme[theme] >= 2 && <span className="theme-shared">Shared by {perTheme[theme]} selected cases</span>}
          </li>
        ))}
      </ul>
      {untagged > 0 && (
        <p className="fine-note">
          {untagged} labelled {untagged === 1 ? "case" : "cases"} did not strongly match any theme.
        </p>
      )}
    </section>
  );
}

export default function ComparisonPage({ caseNames, onBack, onOpenSection }) {
  const report = useService();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [results, setResults] = useState([]);
  const [themeStats, setThemeStats] = useState(null);
  const [attempt, setAttempt] = useState(0);

  const [excerptLoading, setExcerptLoading] = useState(false);
  const [excerptError, setExcerptError] = useState(null);
  const [excerpt, setExcerpt] = useState(null);
  const [copied, setCopied] = useState(false);
  const [speaking, setSpeaking] = useState(null);

  useEffect(() => () => stopSpeaking(), []);

  function toggleListen(item) {
    if (!isSpeechSynthesisSupported()) return;
    if (speaking === item.case_name) {
      stopSpeaking();
      setSpeaking(null);
    } else {
      setSpeaking(item.case_name);
      speakText(item.summary, () => setSpeaking(item.case_name), () => setSpeaking(null));
    }
  }

  async function handleGenerateExcerpt() {
    setExcerptLoading(true);
    setExcerptError(null);
    setExcerpt(null);
    try {
      const res = await authFetch(`${API_BASE}/judgments/citation-excerpt`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ case_names: caseNames }),
      });
      if (!res.ok) throw await apiError(res, "Citation excerpt failed");
      const data = await res.json();
      reportResponses(report, data);
      setExcerpt(data?.excerpt ? data : null);
    } catch (err) {
      const state = errorState(err, "Failed to write the citation excerpt.");
      if (state.busy) report("busy");
      setExcerptError(state);
    } finally {
      setExcerptLoading(false);
    }
  }

  async function handleCopyExcerpt() {
    if (!excerpt?.excerpt) return;
    try {
      await navigator.clipboard.writeText(excerpt.excerpt);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // Clipboard blocked: the text stays selectable on the page.
    }
  }

  const fetchAll = useCallback(
    async (isCancelled) => {
      setLoading(true);
      setError(null);
      setResults([]);
      setThemeStats(null);
      const body = JSON.stringify({ case_names: caseNames });
      const post = (path) =>
        authFetch(`${API_BASE}${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body });
      try {
        const [compareRes, themeRes] = await Promise.all([post("/judgments/compare"), post("/judgments/theme-stats")]);
        if (!compareRes.ok) throw await apiError(compareRes, "Comparison failed");
        const data = await compareRes.json();
        if (isCancelled()) return;
        const items = Array.isArray(data.results) ? data.results : [];
        reportResponses(report, items);
        setResults(items);
        // Theme stats are best-effort: they never fail the page.
        if (themeRes.ok) {
          const themeData = await themeRes.json().catch(() => null);
          if (!isCancelled() && themeData?.is_relevant) setThemeStats(themeData);
        }
      } catch (err) {
        if (isCancelled()) return;
        const state = errorState(err, "The comparison could not be loaded.");
        if (state.busy) report("busy");
        setError(state);
      } finally {
        if (!isCancelled()) setLoading(false);
      }
    },
    [caseNames, report]
  );

  useEffect(() => {
    let cancelled = false;
    fetchAll(() => cancelled);
    return () => {
      cancelled = true;
    };
  }, [fetchAll, attempt]);

  const labels = sectionLabels(results);
  const unsectioned = results.filter((item) => !hasSections(item) && item.summary);
  const cols = results.length || caseNames.length;

  return (
    <section className="work compare-page">
      <PageHeader
        title="Compare judgments"
        purpose={`${caseNames.length} judgments side by side: facts, issue, holding, sections and outcome.`}
        back={{ label: "Back to results", onClick: onBack }}
        aside={<ServiceChip />}
      />

      {loading && (
        <div role="status">
          <p className="wait-line">
            Summarising {caseNames.length} judgments… saved summaries open at once; new ones can take up to a minute.
          </p>
          <div className="compare-skeleton" style={{ "--cols": cols }} aria-hidden="true">
            {Array.from({ length: cols * 4 }, (_, i) => (
              <span key={i} className="skeleton-bar" />
            ))}
          </div>
        </div>
      )}

      {error && (
        <ErrorNotice
          error={error}
          what="The comparison"
          onRetry={() => setAttempt((n) => n + 1)}
          extra={
            <button type="button" className="btn-quiet btn-sm" onClick={onBack}>
              Back to results
            </button>
          }
        />
      )}

      {!loading && !error && results.length > 0 && (
        <>
          {/* Laptop and wider: one row per summary section, one column per case, so each point lines up. */}
          <div className="compare-table-wrap">
            <table className="compare-table" style={{ "--cols": results.length }}>
              <caption className="visually-hidden">Summaries of the selected judgments, section by section</caption>
              <thead>
                <tr>
                  <td className="compare-corner" />
                  {results.map((item) => (
                    <th key={item.case_name} scope="col">
                      <CaseHead
                        item={item}
                        speaking={speaking === item.case_name}
                        onListen={() => toggleListen(item)}
                        onOpenSection={onOpenSection}
                      />
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {labels.map((label) => (
                  <tr key={label}>
                    <th scope="row">{label}</th>
                    {results.map((item) => {
                      const body = sectionBody(item, label);
                      return (
                        <td key={item.case_name} className={body ? "" : "is-missing"}>
                          {body || NOT_STATED}
                        </td>
                      );
                    })}
                  </tr>
                ))}
                {unsectioned.length > 0 && (
                  <tr>
                    <th scope="row">Summary (not in sections)</th>
                    {results.map((item) => (
                      <td key={item.case_name} className={hasSections(item) ? "is-missing" : ""}>
                        {hasSections(item) ? "See the rows above" : <SummaryBody text={item.summary} />}
                      </td>
                    ))}
                  </tr>
                )}
                <tr className="compare-checks">
                  <th scope="row">Checks</th>
                  {results.map((item) => (
                    <td key={item.case_name}>
                      <CaseChecks item={item} />
                    </td>
                  ))}
                </tr>
              </tbody>
            </table>
          </div>

          {/* Phones and narrow windows: one block per case, same content. */}
          <div className="compare-stack">
            {results.map((item) => (
              <article key={item.case_name} className="compare-stack-case">
                <CaseHead
                  item={item}
                  speaking={speaking === item.case_name}
                  onListen={() => toggleListen(item)}
                  onOpenSection={onOpenSection}
                />
                {hasSections(item) ? (
                  <dl className="compare-stack-sections">
                    {labels.map((label) => {
                      const body = sectionBody(item, label);
                      return (
                        <div key={label}>
                          <dt>{label}</dt>
                          <dd className={body ? "" : "is-missing"}>{body || NOT_STATED}</dd>
                        </div>
                      );
                    })}
                  </dl>
                ) : (
                  item.summary && <CaseSummary data={item} />
                )}
                <CaseChecks item={item} />
              </article>
            ))}
          </div>

          <section className="compare-block" aria-labelledby="excerpt-h">
            <h2 id="excerpt-h" className="block-title">
              Citation excerpt
            </h2>
            <p className="block-lede">
              A citable paragraph drawn from these judgments: citations and phrasing only, no reasoning or outcome. The
              decision stays yours.
            </p>
            {!excerpt && (
              <button type="button" className="btn-quiet" disabled={excerptLoading} aria-busy={excerptLoading} onClick={handleGenerateExcerpt}>
                {excerptLoading ? "Writing the excerpt…" : "Write a citation excerpt"}
              </button>
            )}
            {excerptError && <ErrorNotice error={excerptError} what="The excerpt" onRetry={handleGenerateExcerpt} />}
            {excerpt && (
              <div className="inline-region" role="region" aria-label="Citation excerpt">
                <SavedNote response={excerpt} what="excerpt" />
                <blockquote className="excerpt-quote">
                  <p>{excerpt.excerpt}</p>
                </blockquote>
                <CitationCheck
                  check={excerpt}
                  sourceLabel="Quoted inside the compared judgments"
                  notFoundText="Not found among the compared cases or their summaries."
                />
                <div className="inline-region-actions">
                  <ResultAction icon={COPY} onClick={handleCopyExcerpt}>
                    {copied ? "Copied" : "Copy excerpt"}
                  </ResultAction>
                  <span className="visually-hidden" role="status">
                    {copied ? "Excerpt copied to the clipboard" : ""}
                  </span>
                </div>
                <StatusLine level="info">Citation assembly only. It is not a legal finding or decision.</StatusLine>
              </div>
            )}
          </section>

          {themeStats && <ThemeStats stats={themeStats} caseNames={caseNames} />}
        </>
      )}
    </section>
  );
}
