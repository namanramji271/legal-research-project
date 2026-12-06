import { Fragment, useCallback, useDeferredValue, useEffect, useMemo, useRef, useState } from "react";
import { API_BASE, authFetch } from "../api.js";
import { apiError, errorState } from "../apiErrors.js";
import { pageTitle } from "../brand.js";
import Icon from "../components/Icon.jsx";
import PageHeader from "../components/PageHeader.jsx";
import PrecedentLinks from "../components/PrecedentLinks.jsx";
import SaveButton from "../components/SaveButton.jsx";
import { SectionBadges } from "../components/ResultParts.jsx";
import { ErrorNotice } from "../components/ServiceStatus.jsx";
import StatusLine from "../components/StatusLine.jsx";
import { prefersReducedMotion } from "../landing/motion.js";
import {
  blockLabel, copiedCitation, exportFileName, exportQuery, findMatches, isExportable, pageLabel, highlightNotice, readerHash,
  readerHeader, readerQuery, segmentText, stepMatch,
} from "../utils/reader.js";
import "./judgmentReader.css";

const OTHER_REPORT_NOTE = "The text below seems to be from the next case in the law report, not this judgment.";
const PARA_1_NOTE = "Paragraph 1 is not marked in this text.";
const PARTS_NOTE =
  "The court’s paragraph numbers are not marked in this text, so LexBridge splits it into parts. Part numbers are ours, not the court’s, so a copied citation gives the page where it is known, or else the citation alone.";

function blockId(key) {
  return `jr-${key}`;
}

/** Bring a block into view and focus it; with `toMark`, the start of the marked passage in it
 * (a chunk often starts partway through a long paragraph). */
function scrollToBlock(key, { toMark = false, instant = false } = {}) {
  const el = document.getElementById(blockId(key));
  if (!el) return;
  const target = (toMark && el.querySelector(".jr-hl")) || el;
  target.scrollIntoView({ block: "start", behavior: instant || prefersReducedMotion() ? "auto" : "smooth" });
  el.focus({ preventScroll: true });
}

const FORMAT_NAMES = { docx: "Word", txt: "text" };

/** Save a downloaded file (the blob way, as Search's case-file export does). */
function saveBlob(blob, name) {
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => window.URL.revokeObjectURL(url), 1000);
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // Clipboard API refused (insecure context or permission): the old way.
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand("copy");
    area.remove();
    return ok;
  }
}

/**
 * The judgment reader (feat/judgment-reader P3): the whole judgment as the court's numbered
 * paragraphs (or LexBridge's parts), the passage that was followed into it marked, search within,
 * and a copied citation with the paragraph. Reached by #/judgment/<doc_id>[/<block>] (utils/reader.js).
 */
export default function JudgmentReaderPage({ target, role, onClose, onOpenSection }) {
  const { docId: linkDocId, caseName, key: targetKey, chunkId, excerpt } = target;
  const [state, setState] = useState({ status: "loading", data: null, error: null });
  const [attempt, setAttempt] = useState(0);
  const [query, setQuery] = useState("");
  const [current, setCurrent] = useState(-1);
  const [copied, setCopied] = useState("");
  const [copiedKey, setCopiedKey] = useState(null); // the button that says "Copied" for a moment
  const [selected, setSelected] = useState(() => new Set()); // block keys chosen for "Download selected"
  const [downloading, setDownloading] = useState(null); // "whole|docx", "selected|txt", ...
  const [downloadError, setDownloadError] = useState(null); // {where: "whole"|"selected", error}
  const deferredQuery = useDeferredValue(query);
  const searchRef = useRef(null);
  const scrolledFor = useRef(null);

  useEffect(() => {
    let cancelled = false;
    setState({ status: "loading", data: null, error: null });
    scrolledFor.current = null;
    window.scrollTo(0, 0); // opened over a scrolled page (Search, Ask): start at the top
    authFetch(`${API_BASE}${readerQuery({ docId: linkDocId, caseName, chunkId, excerpt })}`)
      .then(async (response) => {
        if (!response.ok) throw await apiError(response, "Opening the judgment failed");
        return response.json();
      })
      .then((data) => !cancelled && setState({ status: "ready", data, error: null }))
      .catch((error) => !cancelled && setState({ status: "error", data: null, error: { ...errorState(error), status: error.status } }));
    return () => {
      cancelled = true;
    };
  }, [linkDocId, caseName, chunkId, excerpt, attempt]);

  const data = state.data;
  const docId = data?.doc_id || linkDocId;

  // Another judgment: nothing chosen, no old download error.
  useEffect(() => {
    setSelected(new Set());
    setDownloadError(null);
  }, [docId]);

  // A link by case name (Compare) becomes the doc_id link once the judgment is known.
  useEffect(() => {
    if (caseName && data?.doc_id) {
      window.history.replaceState(window.history.state, "", readerHash({ docId: data.doc_id }));
    }
  }, [caseName, data]);
  const header = useMemo(() => (data ? readerHeader(data, role) : null), [data, role]);

  useEffect(() => {
    if (header) document.title = pageTitle(header.tabTitle);
  }, [header]);

  // On open: go to the block in the link, else to the marked passage. Later: follow the link's block.
  useEffect(() => {
    if (!data) return;
    const key = targetKey || data.highlight?.first_key || null;
    const marker = `${docId}|${key}`;
    if (!key || scrolledFor.current === marker) return;
    // On open, wait for the reading font: a smooth scroll aimed before the text reflows lands short.
    const opening = !scrolledFor.current;
    scrolledFor.current = marker;
    const go = () => requestAnimationFrame(() => scrollToBlock(key, { toMark: !targetKey, instant: opening }));
    if (opening && document.fonts?.ready) document.fonts.ready.then(go);
    else go();
  }, [data, docId, targetKey]);

  const paragraphs = useMemo(() => data?.paragraphs || [], [data]);
  const matches = useMemo(() => findMatches(paragraphs, deferredQuery), [paragraphs, deferredQuery]);
  const matchesByKey = useMemo(() => {
    const map = new Map();
    matches.forEach((m, index) => {
      if (!map.has(m.key)) map.set(m.key, []);
      map.get(m.key).push({ ...m, index });
    });
    return map;
  }, [matches]);
  const highlightByKey = useMemo(
    () => new Map((data?.highlight?.ranges || []).map((r) => [r.key, r])),
    [data],
  );

  useEffect(() => setCurrent(matches.length ? 0 : -1), [matches]);

  useEffect(() => {
    if (current < 0) return;
    const el = document.querySelector(`[data-match="${current}"]`);
    el?.scrollIntoView({ block: "center", behavior: prefersReducedMotion() ? "auto" : "smooth" });
  }, [current, matches]);

  const step = useCallback((direction) => setCurrent((c) => stepMatch(c, matches.length, direction)), [matches.length]);

  useEffect(() => {
    if (!copiedKey) return undefined;
    const timer = setTimeout(() => setCopiedKey(null), 2000);
    return () => clearTimeout(timer);
  }, [copiedKey]);

  async function copy(text, buttonKey) {
    if (!text) return;
    const ok = await copyText(text);
    setCopied(ok ? `Copied: ${text}` : "Could not copy. Select the text and copy it instead.");
    setCopiedKey(ok ? buttonKey : null);
  }

  function toggleSelected(key) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  /** Download the whole judgment (keys null) or the chosen blocks, in the judgment's order. */
  async function download(format, keys = null) {
    const where = keys ? "selected" : "whole";
    const path = exportQuery({ docId, format, keys });
    if (!path || downloading) return;
    const name = exportFileName(docId, format, Boolean(keys));
    setDownloading(`${where}|${format}`);
    setDownloadError(null);
    setCopied(`Preparing the ${FORMAT_NAMES[format]} file…`);
    try {
      const response = await authFetch(`${API_BASE}${path}`);
      if (!response.ok) throw await apiError(response, "The download failed");
      saveBlob(await response.blob(), name);
      setCopied(`Downloaded ${name}`);
    } catch (error) {
      setDownloadError({ where, format, keys, error: errorState(error, "The download failed.") });
      setCopied("");
    } finally {
      setDownloading(null);
    }
  }

  if (state.status === "loading") {
    return (
      <div className="jr-page">
        <PageHeader title="Judgment" back={{ label: "Close judgment", onClick: onClose }} />
        <p className="jr-loading" role="status">Opening the judgment…</p>
      </div>
    );
  }

  if (state.status === "error") {
    const missing = state.error.status === 404;
    return (
      <div className="jr-page">
        <PageHeader title="Judgment" back={{ label: "Close judgment", onClick: onClose }} />
        {missing ? (
          <StatusLine level="notice" word="Not in the collection." as="div">
            This judgment is not in LexBridge’s collection of Supreme Court judgments. The link may be old or mistyped.
          </StatusLine>
        ) : (
          <ErrorNotice error={state.error} what="The judgment" plain={role === "public"} onRetry={() => setAttempt((n) => n + 1)} />
        )}
      </div>
    );
  }

  const notice = highlightNotice(data.highlight, paragraphs, data.opinions);
  const plain = role === "public";
  const wholeCitation = copiedCitation(data, null, role);
  const meta = [data.court, data.year ? `decided ${data.year}` : null].filter(Boolean).join(" · ");
  const chosenKeys = paragraphs.filter((p) => selected.has(p.key) && isExportable(p)).map((p) => p.key);

  const downloadButtons = (where, keys) =>
    ["docx", "txt"].map((format) => (
      <button key={format} type="button" className="result-action" onClick={() => download(format, keys)}>
        <Icon name="download" />
        {downloading === `${where}|${format}` ? "Preparing…" : format === "docx" ? "Word (.docx)" : "Text (.txt)"}
      </button>
    ));
  const downloadErrorFor = (where) =>
    downloadError?.where === where && (
      <ErrorNotice
        error={downloadError.error}
        what="The download"
        plain={plain}
        onRetry={() => download(downloadError.format, downloadError.keys)}
      />
    );

  return (
    <div className="jr-page">
      <PageHeader
        title={header.title}
        back={{ label: "Close judgment", onClick: onClose }}
        aside={
          <span className="jr-head-actions">
            {wholeCitation && (
              <button type="button" className="result-action" onClick={() => copy(wholeCitation, "whole")}>
                {copiedKey === "whole" ? "Copied" : "Copy citation"}
              </button>
            )}
            <SaveButton target={{ kind: "judgment", docId }} what="this judgment" />
          </span>
        }
      />
      <div className="jr-meta">
        {data.citation && <span className="jr-cite">{data.citation}</span>}
        {meta && <span>{meta}</span>}
      </div>
      {header.note && <p className="jr-public-note">{header.note}</p>}
      <SectionBadges equivalents={data.bns_equivalents} ipcSections={data.ipc_sections} onOpenSection={onOpenSection} />

      <div className="jr-download" role="group" aria-labelledby="jr-download-label" aria-describedby="jr-download-hint">
        <span id="jr-download-label" className="jr-download-label">Download the judgment</span>
        {downloadButtons("whole", null)}
        <span id="jr-download-hint" className="jr-download-hint">
          Or tick “Select” beside passages to download only those.
          {data.has_other_report && " Text from the next case in the law report is left out."}
        </span>
      </div>
      {downloadErrorFor("whole")}

      {data.headnote && (
        <details className="jr-headnote">
          <summary>Law reporter’s summary (headnote), not the court’s words</summary>
          <p className="jr-headnote-text">{data.headnote}</p>
        </details>
      )}
      <PrecedentLinks docId={docId} role={role} />

      <div className="jr-tools" role="search" aria-label="Search within this judgment">
        <label className="jr-search">
          <span className="visually-hidden">Search within this judgment</span>
          <input
            ref={searchRef}
            type="search"
            value={query}
            placeholder="Search within this judgment"
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                step(event.shiftKey ? -1 : 1);
              } else if (event.key === "Escape" && query) {
                event.preventDefault();
                setQuery("");
              }
            }}
            aria-describedby="jr-search-count jr-search-keys"
          />
        </label>
        <span id="jr-search-count" className="jr-count" aria-live="polite">
          {deferredQuery.trim().length < 2 ? "" : matches.length === 0 ? "No matches" : `${current + 1} of ${matches.length}`}
        </span>
        <button type="button" className="result-action" onClick={() => step(-1)} disabled={matches.length === 0}>
          Previous
        </button>
        <button type="button" className="result-action" onClick={() => step(1)} disabled={matches.length === 0}>
          Next
        </button>
        <span id="jr-search-keys" className="jr-keys">Enter for next · Shift+Enter for previous</span>
      </div>

      {notice && (
        <StatusLine level={notice.level} word={notice.word} as="div" className="jr-notice">
          {notice.text}
          {data.highlight?.found && data.highlight.first_key && (
            <>
              {" "}
              <button type="button" className="text-link" onClick={() => scrollToBlock(data.highlight.first_key, { toMark: true })}>
                Go to the passage
              </button>
            </>
          )}
        </StatusLine>
      )}
      {data.numbering === "parts" && (
        <StatusLine level="info" className="jr-parts-note">{PARTS_NOTE}</StatusLine>
      )}

      <article className="jr-text" aria-label={plain ? "Judgment text" : `Judgment text: ${header.title}`}>
        {paragraphs.map((p, index) => {
          const label = blockLabel(p, data.opinions);
          const runs = segmentText(p.text, highlightByKey.get(p.key) || null, matchesByKey.get(p.key) || [], current);
          const marked = highlightByKey.has(p.key);
          const other = p.kind === "other_report";
          const opinionStart = data.opinions > 1 && p.opinion > 1 && paragraphs[index - 1]?.opinion !== p.opinion;
          return (
            <Fragment key={p.key}>
              {opinionStart && <h2 className="jr-opinion">Opinion {p.opinion}</h2>}
              {other && (
                <div className="jr-divider" role="separator">
                  <StatusLine level="caution" as="p">{OTHER_REPORT_NOTE}</StatusLine>
                </div>
              )}
              {index === 0 && data.para_1_marked === false && (
                <StatusLine level="info" className="jr-para1-note">{PARA_1_NOTE}</StatusLine>
              )}
              <section
                id={blockId(p.key)}
                className={`jr-block jr-block-${p.kind}${marked ? " is-marked" : ""}`}
                tabIndex={-1}
                aria-label={label || (other ? "Text from the next case" : "Opening of the judgment")}
              >
                <div className="jr-gutter">
                  {label && (
                    <a className="jr-label" href={readerHash({ docId, key: p.key, chunkId, excerpt })}>
                      {label}
                    </a>
                  )}
                  {pageLabel(p) && <span className="jr-page-no">{pageLabel(p)}</span>}
                  {isExportable(p) && (
                    <label className="jr-pick">
                      <input type="checkbox" checked={selected.has(p.key)} onChange={() => toggleSelected(p.key)} />
                      <span>Select</span>
                      <span className="visually-hidden"> {label || "the opening of the judgment"} for download</span>
                    </label>
                  )}
                </div>
                <div className="jr-body">
                  <p className="jr-para">
                    {runs.map((run, i) => {
                      const cls = [run.highlight ? "jr-hl" : "", run.match !== null ? "jr-match" : "", run.current ? "is-current" : ""]
                        .filter(Boolean)
                        .join(" ");
                      return cls ? (
                        <mark key={i} className={cls} data-match={run.match ?? undefined}>
                          {run.text}
                        </mark>
                      ) : (
                        <Fragment key={i}>{run.text}</Fragment>
                      );
                    })}
                  </p>
                  {p.pinpoint && (
                    <button
                      type="button"
                      className="result-action jr-copy"
                      onClick={() => copy(copiedCitation(data, p, role), p.key)}
                      aria-label={`Copy citation for ${label || "the opening of the judgment"}`}
                    >
                      {copiedKey === p.key ? "Copied" : "Copy citation"}
                    </button>
                  )}
                  {isExportable(p) && (
                    <SaveButton
                      target={{ kind: "paragraph", docId, key: p.key }}
                      what={label || "the opening of the judgment"}
                      className="jr-save"
                    />
                  )}
                </div>
              </section>
            </Fragment>
          );
        })}
      </article>

      {chosenKeys.length > 0 && (
        <div className="jr-selbar" role="region" aria-label="Selected passages">
          <span className="jr-selbar-count">
            {chosenKeys.length} {chosenKeys.length === 1 ? "passage" : "passages"} selected
          </span>
          <span className="jr-selbar-label">Download selected:</span>
          {downloadButtons("selected", chosenKeys)}
          <button type="button" className="result-action" onClick={() => setSelected(new Set())}>
            Clear selection
          </button>
          {downloadErrorFor("selected")}
        </div>
      )}

      <p className="visually-hidden" role="status" aria-live="polite">{copied}</p>
      <footer className="jr-foot">
        <p>{data.attribution}</p>
        <p>
          Paragraphs as LexBridge reads them ({data.splitter_version}). The court’s paragraph numbers do not change; part
          numbers may change when LexBridge improves how it reads the text.
        </p>
      </footer>
    </div>
  );
}
