import { useRef, useState } from "react";
import { API_BASE, authFetch } from "../api.js";
import { apiError, errorState } from "../apiErrors.js";
import { SectionChip } from "./SectionChip.jsx";
import StatusLine from "./StatusLine.jsx";
import { ErrorNotice } from "./ServiceStatus.jsx";
import {
  CHECK_MAX_CHARS,
  codeClass,
  codeName,
  highlightSegments,
  isCheckableFile,
  summaryLine,
} from "../utils/sectionCheck.js";
import "./sectionCheck.css";

// IPC <-> BNS, "Check a document": POST /mapping/check-text (pasted) or /mapping/check-file (.txt/.pdf,
// the server returns the text it read). No Gemini. Lists every IPC/BNS section found, in document
// order, with the mapping, number collision, legal-status note and a link to the Look up tab.

const number = new Intl.NumberFormat("en-IN");

function Chip({ code, section, act }) {
  if (code === "IPC" || code === "BNS") return <SectionChip code={code} number={section} />;
  if (code === "unstated") {
    return (
      <span className="chk-chip chk-chip-unstated">
        <span className="chk-chip-code">Section</span> {section}
      </span>
    );
  }
  return (
    <span className="chk-chip chk-chip-other">
      <span className="chk-chip-code">{act}</span> s. {section}
    </span>
  );
}

function Meaning({ m, plain, onOpen }) {
  const target = m.mapped[0];
  return (
    <div className="chk-meaning">
      <div className="chk-mapline">
        <SectionChip code={m.code} number={m.section} />
        {target ? (
          <>
            <span className="chk-arrow" aria-hidden="true">→</span>
            <span className="visually-hidden">maps to</span>
            <SectionChip code={target.code} number={target.section} />
          </>
        ) : (
          <span className="chk-muted">
            {plain ? "This tool doesn’t have a match for this section yet." : "Not in this tool’s mapping table."}
          </span>
        )}
        {m.has_detail && (
          <button type="button" className="text-link chk-open" onClick={() => onOpen(m.code, m.section)}>
            Open {m.code} {m.section}
            <span className="visually-hidden"> in Look up</span>
          </button>
        )}
      </div>
      {m.title && <p className="chk-title">{m.title}</p>}
      {m.read_as && (
        <p className="chk-muted">
          Read as {m.code} {m.read_as}.
        </p>
      )}
    </div>
  );
}

function Collision({ result, plain }) {
  const c = result.collision;
  if (!c) return null;
  const other = result.code === "IPC" ? "BNS" : "IPC";
  if (!c[other]) return null;
  return (
    <StatusLine level="caution" word="Same number, different offence." as="div" className="chk-note">
      {plain ? `In the ${codeName(other, true)}, section ${c.number}` : `${other} ${c[other].section}`} is{" "}
      {c[other].title}. Check which code the document means.
    </StatusLine>
  );
}

function ResultRow({ result, plain, onOpen, onShow }) {
  const count = result.count;
  return (
    <li className={`chk-row ${codeClass(result.code)}`}>
      <div className="chk-row-head">
        <Chip code={result.code} section={result.section} act={result.act} />
        <span className="chk-count">
          {count} {count === 1 ? "mention" : "mentions"}
        </span>
        <button type="button" className="btn-quiet btn-sm" onClick={() => onShow(result)}>
          Show in text
          <span className="visually-hidden">
            {" "}
            ({result.code === "other" ? `${result.act} s. ${result.section}` : `${result.code === "unstated" ? "Section" : result.code} ${result.section}`})
          </span>
        </button>
      </div>

      {(result.code === "IPC" || result.code === "BNS") && (
        <>
          <Meaning m={result} plain={plain} onOpen={onOpen} />
          <Collision result={result} plain={plain} />
          {result.status_note && (
            <StatusLine level="notice" word="Legal status." as="div" className="chk-note">
              {result.status_note}
            </StatusLine>
          )}
        </>
      )}

      {result.code === "unstated" && (
        <>
          <StatusLine level="caution" word="Code not stated." as="div" className="chk-note">
            {plain
              ? `The text says “Section ${result.section}” without naming the law. It means different things in each:`
              : `No code is named, so both meanings are shown; neither is assumed.`}
          </StatusLine>
          {result.meanings.map((m) => (
            <div key={m.code} className="chk-alt">
              <Meaning m={m} plain={plain} onOpen={onOpen} />
              {m.status_note && (
                <StatusLine level="notice" word="Legal status." as="div" className="chk-note">
                  {m.status_note}
                </StatusLine>
              )}
            </div>
          ))}
        </>
      )}

      {result.code === "other" && (
        <p className="chk-muted">
          Other Act, not mapped.{" "}
          {plain
            ? "This tool only matches sections of the Indian Penal Code and the Bharatiya Nyaya Sanhita."
            : "Only IPC and BNS sections are mapped here."}
        </p>
      )}
    </li>
  );
}

export default function SectionCheck({ plain = false, onOpen }) {
  const [text, setText] = useState("");
  const [checked, setChecked] = useState(null); // {text, data, filename}
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [hint, setHint] = useState("");
  const [lastRequest, setLastRequest] = useState(null);
  const requestRef = useRef(0);
  const docRef = useRef(null);
  const headingRef = useRef(null);
  const fileRef = useRef(null);
  const cursor = useRef({});

  async function run(request) {
    const id = ++requestRef.current;
    setLastRequest(request);
    setLoading(true);
    setError(null);
    setHint("");
    try {
      const response =
        request.kind === "text"
          ? await authFetch(`${API_BASE}/mapping/check-text`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ text: request.text }),
            })
          : await authFetch(`${API_BASE}/mapping/check-file`, { method: "POST", body: request.form });
      if (!response.ok) throw await apiError(response, "The check failed");
      const data = await response.json();
      if (id !== requestRef.current) return;
      const shown = request.kind === "text" ? request.text : data.text;
      if (request.kind === "file") setText(data.text);
      cursor.current = {};
      setChecked({ text: shown, data, filename: request.filename || null });
      requestAnimationFrame(() => headingRef.current?.focus());
    } catch (err) {
      if (id === requestRef.current) setError(errorState(err, "The check failed."));
    } finally {
      if (id === requestRef.current) setLoading(false);
    }
  }

  function submit(event) {
    event.preventDefault();
    if (!text.trim()) {
      setHint("Paste some text first, or choose a .txt or .pdf file.");
      return;
    }
    if (text.length > CHECK_MAX_CHARS) {
      setHint(`The text is ${number.format(text.length)} characters; the limit is ${number.format(CHECK_MAX_CHARS)}. Check it in parts.`);
      return;
    }
    run({ kind: "text", text });
  }

  function pickFile(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    if (!isCheckableFile(file.name)) {
      setHint("Only .txt and .pdf files can be checked. For a photo, type or paste the text instead.");
      return;
    }
    const form = new FormData();
    form.append("file", file);
    run({ kind: "file", form, filename: file.name });
  }

  function edit() {
    requestRef.current += 1;
    setChecked(null);
    setError(null);
    setLoading(false);
  }

  // "Show in text": each press moves to the next mention of that section and focuses its mark.
  function show(result) {
    const key = `${result.code}|${result.act}|${result.section}`;
    const refs = [...new Set(result.mentions.map((m) => m.reference))];
    const at = ((cursor.current[key] ?? -1) + 1) % refs.length;
    cursor.current[key] = at;
    const mark = docRef.current?.querySelector(`[data-ref="${refs[at]}"]`);
    if (mark) {
      mark.focus({ preventScroll: true });
      mark.scrollIntoView({ block: "center", behavior: "smooth" });
    }
  }

  const data = checked?.data;
  const sections = data?.sections || [];

  return (
    <div className="chk">
      <p className="chk-intro">
        {plain
          ? "Paste an FIR, charge sheet or notes, or choose a .txt or .pdf file. LexBridge lists each section of the Indian Penal Code (IPC) or the Bharatiya Nyaya Sanhita (BNS) it finds and its number in the other law. It reads the words only; it does not say whether a charge is right."
          : "Paste an FIR, charge sheet or notes, or choose a .txt or .pdf file. Every IPC and BNS section reference is listed with its counterpart, number collisions and status notes. Words only; no AI."}
      </p>

      {!checked && (
        <form className="chk-form" onSubmit={submit} noValidate>
          <label className="chk-label" htmlFor="chk-text">
            Text to check
          </label>
          <textarea
            id="chk-text"
            className="chk-input"
            rows={8}
            value={text}
            spellCheck={false}
            placeholder="FIR No. 217/2024 … registered u/s 302/34 IPC …"
            aria-describedby={`chk-count${hint ? " chk-hint" : ""}`}
            aria-invalid={Boolean(hint)}
            onChange={(event) => {
              setText(event.target.value);
              if (hint) setHint("");
            }}
            onKeyDown={(event) => {
              if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) submit(event);
            }}
          />
          <div className="chk-actions">
            <span id="chk-count" className={`chk-counter${text.length > CHECK_MAX_CHARS ? " is-over" : ""}`}>
              {number.format(text.length)} / {number.format(CHECK_MAX_CHARS)} characters
            </span>
            <input
              ref={fileRef}
              id="chk-file"
              type="file"
              accept=".txt,.pdf,text/plain,application/pdf"
              className="visually-hidden"
              onChange={pickFile}
              tabIndex={-1}
            />
            <button type="button" className="btn-quiet" onClick={() => fileRef.current?.click()} disabled={loading}>
              Choose .txt or .pdf
            </button>
            <button type="submit" className="btn-app" aria-busy={loading} disabled={loading}>
              {loading ? "Checking…" : "Check sections"}
            </button>
          </div>
          {hint && (
            <StatusLine level="caution" word="Check the input." className="chk-hint">
              <span id="chk-hint">{hint}</span>
            </StatusLine>
          )}
          {loading && (
            <p className="visually-hidden" role="status">
              Checking the text for sections…
            </p>
          )}
          {error && (
            <ErrorNotice error={error} plain={plain} what="The section check" onRetry={lastRequest ? () => run(lastRequest) : undefined} />
          )}
        </form>
      )}

      {checked && (
        <div className="chk-result">
          <div className="chk-result-head">
            <h2 className="chk-heading" tabIndex={-1} ref={headingRef}>
              {sections.length ? summaryLine(data.summary) : "No IPC or BNS sections found"}
            </h2>
            <button type="button" className="btn-quiet btn-sm" onClick={edit}>
              Check other text
            </button>
          </div>
          {checked.filename && (
            <p className="chk-muted">
              Read from {checked.filename}
              {data.truncated &&
                ` (the first ${number.format(CHECK_MAX_CHARS)} of ${number.format(data.char_count)} characters were checked)`}
              .
            </p>
          )}
          {!sections.length && (
            <StatusLine level="info" as="div">
              {checked.text.trim()
                ? "Nothing here reads as a section reference. LexBridge looks for words like “Section 302 IPC”, “u/s 302/34 IPC” or “BNS 103(1)”; a number on its own is not counted."
                : "The file had no text to read. A scanned PDF has pictures of words, not text: type or paste the text instead."}
            </StatusLine>
          )}

          <div className={sections.length ? "chk-grid" : ""}>
            {sections.length > 0 && (
              <section aria-labelledby="chk-list-h">
                <h3 id="chk-list-h" className="chk-subhead">
                  Sections, in the order they appear
                </h3>
                <ol className="chk-list">
                  {sections.map((s) => (
                    <ResultRow key={s.index} result={s} plain={plain} onOpen={onOpen} onShow={show} />
                  ))}
                </ol>
              </section>
            )}
            {checked.text.trim() && (
              <section aria-labelledby="chk-doc-h">
                <h3 id="chk-doc-h" className="chk-subhead">
                  The text, sections marked
                </h3>
                <div className="chk-doc" ref={docRef} tabIndex={0} aria-label="Checked text">
                  {highlightSegments(checked.text, data.references).map((run, i) =>
                    run.ref ? (
                      <mark
                        key={i}
                        className={`chk-mark ${codeClass(run.ref.code)}`}
                        data-ref={run.ref.index}
                        tabIndex={-1}
                      >
                        {run.text}
                        <span className="visually-hidden">
                          {" "}
                          ({run.ref.code === "unstated" ? "code not stated" : run.ref.code === "other" ? "other Act" : run.ref.code})
                        </span>
                      </mark>
                    ) : (
                      <span key={i}>{run.text}</span>
                    ),
                  )}
                </div>
                <p className="chk-legend" aria-hidden="true">
                  <span className="chk-mark chk-ipc">IPC</span> <span className="chk-mark chk-bns">BNS</span>{" "}
                  <span className="chk-mark chk-unstated">code not stated</span>{" "}
                  <span className="chk-mark chk-other">other Act</span>
                </p>
              </section>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
