import { useRef, useState } from "react";
import { API_BASE, authFetch } from "./api";
import { apiError, errorState } from "./apiErrors.js";
import { reportResponses, useService } from "./serviceState.js";
import CaseSummary, { SummaryBody } from "./components/CaseSummary.jsx";
import CitationCheck from "./components/CitationCheck.jsx";
import Icon from "./components/Icon.jsx";
import PageHeader from "./components/PageHeader.jsx";
import PrivacyNote from "./components/PrivacyNote.jsx";
import { ResultAction, ResultRow, SkeletonRows } from "./components/ResultParts.jsx";
import { ErrorNotice, SavedNote, ServiceChip } from "./components/ServiceStatus.jsx";
import StatusLine from "./components/StatusLine.jsx";
import { splitCaseName } from "./utils/caseName.js";
import { CORPUS } from "./evidence.js";

const ALLOWED_EXTENSIONS = [".pdf", ".txt", ".jpg", ".jpeg", ".png"];
const TYPES_TEXT = "PDF, plain text (.txt), or a photo or scan (.jpg, .png)";

function isAllowedFile(file) {
  const lowerName = file?.name?.toLowerCase() || "";
  return ALLOWED_EXTENSIONS.some((extension) => lowerName.endsWith(extension));
}

const SUMMARY_ICON = (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
    <path d="M5 6h14M5 10h14M5 14h9M5 18h6" />
  </svg>
);

/** One judgment summary under a related-judgment row (a region with a left rule, no nested card). */
function JudgmentSummary({ name, state, onRetry }) {
  if (!state.open) return null;
  return (
    <div className="inline-region" role="region" aria-label={`Summary: ${splitCaseName(name).title}`}>
      <div className="inline-region-head">
        <h4>Summary</h4>
      </div>
      {state.loading && (
        <p className="wait-line" role="status">
          Summarising this judgment…
        </p>
      )}
      {state.error && <ErrorNotice error={state.error} what="The summary" onRetry={onRetry} />}
      {state.summary && !state.loading && (
        <>
          <SavedNote response={state.summary} what="summary" />
          <CaseSummary data={state.summary} />
          <CitationCheck check={state.summary} sourceLabel="Quoted inside this judgment" notFoundText="Not found in this judgment's text." />
        </>
      )}
    </div>
  );
}

export default function DocumentUploadPage({ onOpenSection }) {
  const report = useService();
  const inputRef = useRef(null);
  const pickRef = useRef(null);
  const [file, setFile] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [result, setResult] = useState(null);

  const [docSummaryLoading, setDocSummaryLoading] = useState(false);
  const [docSummaryError, setDocSummaryError] = useState(null);
  const [docSummary, setDocSummary] = useState(null);

  // Per related judgment: { open, loading, error, summary }
  const [cardSummaries, setCardSummaries] = useState({});
  const [expanded, setExpanded] = useState({});

  function resetResults() {
    setResult(null);
    setDocSummary(null);
    setDocSummaryError(null);
    setCardSummaries({});
    setExpanded({});
  }

  function handleFileChange(event) {
    const selected = event.target.files?.[0] || null;
    setError(null);
    resetResults();
    if (selected && !isAllowedFile(selected)) {
      setError({ message: `This file type isn't supported. Use a ${TYPES_TEXT}.` });
      setFile(null);
      event.target.value = "";
      return;
    }
    setFile(selected);
  }

  async function handleUpload(event) {
    event?.preventDefault();
    if (!file) {
      setError({ message: `Choose a file first: a ${TYPES_TEXT}.` });
      pickRef.current?.focus();
      return;
    }
    setLoading(true);
    setError(null);
    resetResults();
    const formData = new FormData();
    formData.append("file", file);
    try {
      const response = await authFetch(`${API_BASE}/documents/upload`, { method: "POST", body: formData });
      if (!response.ok) throw await apiError(response, "Upload failed");
      setResult(await response.json());
    } catch (err) {
      setError(errorState(err, "The upload failed."));
    } finally {
      setLoading(false);
    }
  }

  async function handleSummarizeDocument() {
    if (!result?.extracted_text) return;
    setDocSummaryLoading(true);
    setDocSummaryError(null);
    setDocSummary(null);
    try {
      const response = await authFetch(`${API_BASE}/documents/summarize-uploaded`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ extracted_text: result.extracted_text, truncated: Boolean(result.truncated) }),
      });
      if (!response.ok) throw await apiError(response, "Summary failed");
      const data = await response.json();
      reportResponses(report, data);
      setDocSummary(data);
    } catch (err) {
      const state = errorState(err, "The summary failed.");
      if (state.busy) report("busy");
      setDocSummaryError(state);
    } finally {
      setDocSummaryLoading(false);
    }
  }

  function setCard(name, patch) {
    setCardSummaries((prev) => ({ ...prev, [name]: { ...(prev[name] ?? {}), ...patch } }));
  }

  async function fetchJudgmentSummary(name) {
    setCard(name, { open: true, loading: true, error: null, summary: null });
    try {
      const response = await authFetch(`${API_BASE}/judgments/${encodeURIComponent(name)}/summary`);
      if (!response.ok) throw await apiError(response, "Summary failed");
      const data = await response.json();
      reportResponses(report, data);
      setCard(name, { loading: false, summary: data });
    } catch (err) {
      const state = errorState(err, "The summary failed.");
      if (state.busy) report("busy");
      setCard(name, { loading: false, error: state });
    }
  }

  function toggleJudgmentSummary(name) {
    const current = cardSummaries[name];
    if (current?.open) setCard(name, { open: false });
    else if (current?.summary) setCard(name, { open: true });
    else fetchJudgmentSummary(name);
  }

  const related = result?.related_judgments || [];
  const hasText = Boolean(result?.extracted_text && result.extracted_text.trim().length >= 10);

  return (
    <section className="work upload-page">
      <PageHeader
        title="Upload a document"
        purpose="Read a petition, FIR or judgment and find related judgments in the collection."
        aside={<ServiceChip />}
      />

      <form className="upload-form" onSubmit={handleUpload}>
        <label className="upload-label" htmlFor="upload-file">
          Document
        </label>
        <p id="upload-hint" className="upload-hint">
          {TYPES_TEXT}. Photos work best with clear printed or typed text; handwriting may not be read reliably.
        </p>
        <PrivacyNote kind="upload" />
        <div className="upload-row">
          <input
            id="upload-file"
            ref={inputRef}
            className="visually-hidden"
            type="file"
            accept=".pdf,.txt,.jpg,.jpeg,.png"
            tabIndex={-1}
            aria-hidden="true"
            onChange={handleFileChange}
          />
          <button
            type="button"
            ref={pickRef}
            className="btn-quiet upload-pick"
            aria-describedby="upload-hint"
            onClick={() => inputRef.current?.click()}
          >
            <span className="upload-pick-text">{file ? `Change file: ${file.name}` : "Choose a file"}</span>
          </button>
          <button className="btn-app" type="submit" disabled={loading} aria-busy={loading}>
            <Icon name="upload" />
            {loading ? "Reading…" : "Upload and read"}
          </button>
        </div>
      </form>

      {!file && !result && !loading && !error && (
        <div className="upload-empty">
          <p className="search-empty-label">What happens</p>
          <ol className="upload-steps">
            <li>The text is extracted from your file (photos and scans are read with OCR).</li>
            <li>Passages from it are searched against the {CORPUS.judgments} judgments in the collection.</li>
            <li>You can ask for an AI summary of the document or of any related judgment.</li>
          </ol>
        </div>
      )}

      {error && <ErrorNotice error={error} what="The upload" onRetry={file ? () => handleUpload() : undefined} />}

      {loading && (
        <div>
          <p className="wait-line" role="status">
            Reading {file?.name || "the file"} and finding related judgments…
          </p>
          <SkeletonRows count={3} />
        </div>
      )}

      {!loading && result && !hasText && (
        <StatusLine level="notice" word="No readable text.">
          Nothing could be read from this file. If it is a photo, try a clearer one with printed text.
        </StatusLine>
      )}

      {!loading && result && hasText && (
        <>
          <section className="upload-doc" aria-labelledby="doc-h">
            <h2 id="doc-h" className="block-title">
              {result.filename}
            </h2>
            <p className="result-meta">
              <span>{result.char_count.toLocaleString()} characters read</span>
            </p>
            <details className="upload-extract">
              <summary>Show the extracted text</summary>
              <pre className="upload-extract-text">{result.extracted_text}</pre>
            </details>
            <div className="upload-actions">
              <ResultAction
                icon={SUMMARY_ICON}
                disabled={docSummaryLoading}
                aria-busy={docSummaryLoading}
                onClick={handleSummarizeDocument}
              >
                {docSummaryLoading ? "Summarising…" : docSummary ? "Summarise again" : "Summarise this document"}
              </ResultAction>
            </div>
            {docSummaryLoading && (
              <p className="wait-line" role="status">
                Writing a summary of the document…
              </p>
            )}
            {docSummaryError && <ErrorNotice error={docSummaryError} what="The summary" onRetry={handleSummarizeDocument} />}
            {docSummary && !docSummaryLoading && (
              <div className="inline-region" role="region" aria-label="Document summary">
                <div className="inline-region-head">
                  <h3>Summary</h3>
                </div>
                <SavedNote response={docSummary} what="summary" />
                <SummaryBody text={docSummary.summary} />
                <StatusLine level="info">Written by AI from the extracted text. Check it against the document.</StatusLine>
              </div>
            )}
          </section>

          <section className="upload-related" aria-labelledby="related-h">
            <h2 id="related-h" className="block-title">
              Related judgments
            </h2>
            {related.length === 0 ? (
              <StatusLine level="notice" word="None found.">
                No judgment in the collection shares enough words with this document.
              </StatusLine>
            ) : (
              <>
                <div className="results-line">
                  <p>
                    {related.length} {related.length === 1 ? "judgment" : "judgments"} · ranked by how many sampled
                    passages of your document matched them (keyword match)
                  </p>
                </div>
                <StatusLine level="info">
                  Related by shared words, not by legal meaning: even an unrelated document lists some judgments.
                </StatusLine>
                <ol className="result-list">
                  {related.map((judgment) => {
                    const name = judgment.case_name;
                    const state = cardSummaries[name] ?? {};
                    return (
                      <ResultRow
                        key={name}
                        result={judgment}
                        metaExtra={
                          <span>
                            {judgment.match_count} {judgment.match_count === 1 ? "passage matched" : "passages matched"}
                          </span>
                        }
                        expanded={Boolean(expanded[name])}
                        onToggleExpand={() => setExpanded((prev) => ({ ...prev, [name]: !prev[name] }))}
                        onOpenSection={onOpenSection}
                        actions={
                          <ResultAction
                            icon={SUMMARY_ICON}
                            aria-expanded={Boolean(state.open)}
                            disabled={state.loading}
                            onClick={() => toggleJudgmentSummary(name)}
                          >
                            {state.open ? "Hide summary" : "Summarise"}
                          </ResultAction>
                        }
                      >
                        <JudgmentSummary name={name} state={state} onRetry={() => fetchJudgmentSummary(name)} />
                      </ResultRow>
                    );
                  })}
                </ol>
              </>
            )}
          </section>
        </>
      )}
    </section>
  );
}
