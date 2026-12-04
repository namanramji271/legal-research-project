import { useCallback, useEffect, useId, useRef, useState } from "react";
import { API_BASE, authFetch } from "../api";
import { apiError, errorState } from "../apiErrors.js";
import { CORPUS } from "../evidence.js";
import { prefersReducedMotion } from "../landing/motion.js";
import { reportResponses, useService } from "../serviceState.js";
import { splitWhyThisMatters } from "../utils/askText.js";
import {
  createSpeechRecognition,
  isSpeechRecognitionSupported,
  isSpeechSynthesisSupported,
  speakText,
  stopSpeaking,
} from "../utils/speech.js";
import { AnswerText, SourcesList, TrustLine } from "./AskParts.jsx";
import Icon from "./Icon.jsx";
import MarkdownText from "./MarkdownText.jsx";
import PageHeader from "./PageHeader.jsx";
import { TranslationNotice } from "./ResultParts.jsx";
import { ErrorNotice, SavedNote, ServiceChip } from "./ServiceStatus.jsx";
import PrivacyNote from "./PrivacyNote.jsx";
import StatusLine from "./StatusLine.jsx";

/**
 * Ask (shape-plan 4.2; preview D Q1-Q5). Lawyer and judge: one answer; public: the same in plain
 * words; student: a multi-turn chat with "Why this matters". The request is unchanged:
 * POST /ask {question, n_results: 5, persona, conversation_history} (test_warm_demo_cache.py).
 */

const QA_RESULT_LIMIT = 5;

// Exact QA check v2 wordings, so a demo on a warmed cache answers them from saved answers.
const EXAMPLES = [
  {
    label: "Point of law",
    questions: [
      "When does the right of private defence of the body, or of property, extend to causing the death of the assailant?",
      "How much weight can a court give to an extra-judicial confession in a murder case?",
    ],
  },
  {
    label: "BNS question",
    questions: [
      "What is the punishment for murder under Section 103 BNS, and when do courts impose death rather than life imprisonment?",
    ],
  },
  {
    label: "Out of scope, to see the refusal",
    questions: ["How is input tax credit claimed under the GST Act?"],
  },
];

const PUBLIC_EXAMPLES = [
  "When does the right of private defence exceed reasonable force?",
  "Can I use force to protect my home from a thief?",
  "What is the difference between murder and causing death by accident?",
];

const STUDENT_EXAMPLES = [
  "When does the right of private defence exceed reasonable force?",
  "What distinguishes murder from culpable homicide not amounting to murder?",
  "How is common intention proven under Section 34?",
];

const STUDENT_FOLLOW_UPS = [
  "Can you give an example?",
  "What's the difference between this and related offences?",
  "Why did the court decide this way?",
];

const WAIT_STEPS = ["Retrieving judgments", "Writing answer", "Checking citations"];

/** Loading (shape-plan 2.5): one wait, named in stages; not a progress bar. */
function WaitLine() {
  return (
    <p className="wait-line ask-wait" role="status">
      {WAIT_STEPS.map((step, i) => (
        <span key={step}>
          {i > 0 && (
            <span className="ask-wait-arrow" aria-hidden="true">
              {" "}
              →{" "}
            </span>
          )}
          {step}
        </span>
      ))}
      <span className="visually-hidden">: this can take a few seconds.</span>
    </p>
  );
}

function ReadAloud({ id, text, activeId, onToggle }) {
  if (!isSpeechSynthesisSupported() || !text) return null;
  const speaking = activeId === id;
  return (
    <button type="button" className="result-action ask-read-aloud" aria-pressed={speaking} onClick={() => onToggle(id, text)}>
      <Icon name={speaking ? "stop" : "speaker"} />
      <span>{speaking ? "Stop reading" : "Read aloud"}</span>
    </button>
  );
}

function VoiceButton({ supported, listening, onClick, labelled }) {
  const label = !supported
    ? "Voice input isn't supported in this browser. Try Chrome or Edge."
    : listening
      ? "Listening. Select to stop."
      : labelled
        ? "Ask by voice"
        : "Speak your question";
  return (
    <button
      type="button"
      className={`btn-quiet ask-voice${labelled ? " ask-voice-labelled" : ""}${listening ? " is-listening" : ""}`}
      disabled={!supported}
      onClick={onClick}
      aria-label={labelled && supported && !listening ? undefined : label}
      aria-pressed={listening}
      title={label}
    >
      <Icon name="mic" />
      {listening ? <span>Listening…</span> : labelled ? <span>Ask by voice</span> : null}
    </button>
  );
}

/** One answer: question, trust line, translation, answer, sources (shared by single and chat). */
function AnswerBlock({
  response,
  question,
  showQuestion = true,
  plain,
  student,
  idPrefix,
  onNavigate,
  onOpenSection,
  speech,
  focusOnArrival = false,
}) {
  const [highlighted, setHighlighted] = useState(null);
  const sourcesRef = useRef(null);
  const headingRef = useRef(null);
  // A2: one-shot answers move focus to their heading so a screen reader announces the new answer
  // (the student chat is a polite live log and keeps focus in its input).
  useEffect(() => {
    if (focusOnArrival) headingRef.current?.focus({ preventScroll: true });
  }, [focusOnArrival, response]);
  const { main, why } = student ? splitWhyThisMatters(response.answer) : { main: response.answer, why: "" };

  const goToSource = useCallback((caseName) => {
    const row = [...(sourcesRef.current?.querySelectorAll(".result-row") || [])].find((r) => r.dataset.case === caseName);
    if (!row) return;
    setHighlighted(caseName);
    row.scrollIntoView({ block: "center", behavior: prefersReducedMotion() ? "auto" : "smooth" });
    row.focus({ preventScroll: true });
  }, []);

  return (
    <article className="ask-answer" aria-labelledby={`${idPrefix}-q`}>
      <h2 className="visually-hidden" tabIndex={-1} ref={headingRef}>
        Answer
      </h2>
      <p id={`${idPrefix}-q`} className={showQuestion ? "ask-question" : "visually-hidden"}>
        <span className="visually-hidden">Question: </span>
        {question}
      </p>
      <TrustLine response={response} plain={plain} idPrefix={idPrefix} onNavigate={onNavigate} />
      <TranslationNotice translations={response.translations} onNavigate={onNavigate} />
      <div className="ask-answer-tools">
        <ReadAloud id={idPrefix} text={response.answer} activeId={speech.activeId} onToggle={speech.toggle} />
      </div>
      <AnswerText text={main} response={response} idPrefix={idPrefix} onGoToSource={goToSource} collapsible={!student} plain={plain} />
      {why && (
        <aside className="ask-why" aria-labelledby={`${idPrefix}-why`}>
          <h3 id={`${idPrefix}-why`} className="ask-why-title">
            Why this matters
          </h3>
          <AnswerText
            text={why}
            response={response}
            idPrefix={`${idPrefix}-why`}
            onGoToSource={goToSource}
            collapsible={false}
            plain={plain}
            showClaimSummary={false}
          />
        </aside>
      )}
      {plain && (
        <p className="ask-disclaimer" role="note">
          General legal information, not legal advice. For your own situation, talk to a qualified lawyer.
        </p>
      )}
      <div ref={sourcesRef}>
        <SourcesList response={response} plain={plain} highlighted={highlighted} onOpenSection={onOpenSection} idPrefix={idPrefix} />
      </div>
    </article>
  );
}

function useSpeech() {
  const [activeId, setActiveId] = useState(null);
  useEffect(() => () => stopSpeaking(), []);
  const toggle = useCallback(
    (id, text) => {
      if (!isSpeechSynthesisSupported()) return;
      if (activeId === id) {
        stopSpeaking();
        setActiveId(null);
        return;
      }
      setActiveId(id);
      speakText(
        text,
        () => setActiveId(id),
        () => setActiveId(null)
      );
    },
    [activeId]
  );
  return { activeId, toggle };
}

function useVoiceInput(onTranscript) {
  const supported = isSpeechRecognitionSupported();
  const [listening, setListening] = useState(false);
  const [voiceError, setVoiceError] = useState("");
  const recognitionRef = useRef(null);

  useEffect(
    () => () => {
      try {
        recognitionRef.current?.abort();
      } catch {
        // already stopped
      }
    },
    []
  );

  function toggle() {
    if (!supported) return;
    setVoiceError("");
    if (listening) {
      try {
        recognitionRef.current?.stop();
      } catch {
        // already stopped
      }
      setListening(false);
      return;
    }
    const recognition = createSpeechRecognition();
    if (!recognition) return;
    recognitionRef.current = recognition;
    setListening(true);
    recognition.onresult = (event) => {
      const transcript = Array.from(event.results)
        .map((r) => r[0]?.transcript || "")
        .join(" ")
        .trim();
      if (transcript) onTranscript(transcript);
    };
    recognition.onerror = (event) => {
      setListening(false);
      recognitionRef.current = null;
      const err = event.error || "";
      if (err === "not-allowed" || err === "permission-denied" || err === "service-not-allowed") {
        setVoiceError(
          "Microphone access is blocked. Allow it in your browser's site settings (the lock icon in the address bar), then reload the page."
        );
      } else if (err === "no-speech") {
        setVoiceError("No speech was detected. Try again.");
      } else if (err === "network") {
        setVoiceError("Voice input needs a network connection. Check it and try again.");
      } else if (err !== "aborted") {
        setVoiceError("Voice input didn't work. Try again.");
      }
    };
    recognition.onend = () => {
      setListening(false);
      recognitionRef.current = null;
    };
    try {
      recognition.start();
    } catch {
      setListening(false);
      recognitionRef.current = null;
      setVoiceError("Voice input didn't work. Try again.");
    }
  }

  return { supported, listening, voiceError, toggle };
}

async function postAsk(question, persona, history, signal) {
  const response = await authFetch(`${API_BASE}/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      question,
      n_results: QA_RESULT_LIMIT,
      persona,
      conversation_history: history,
    }),
    signal,
  });
  if (!response.ok) throw await apiError(response, "Question failed");
  return response.json();
}

async function postImage(file) {
  const formData = new FormData();
  formData.append("file", file);
  const response = await authFetch(`${API_BASE}/documents/explain-image`, { method: "POST", body: formData });
  if (!response.ok) throw await apiError(response, "Upload failed");
  return response.json();
}

const IMAGE_TYPES = ["jpg", "jpeg", "png"];

/**
 * A question handed over from Ctrl+K ({ text }): it is put in the field and focused, never sent
 * (no Gemini call happens until the user presses Ask). Keyed on the object, so the same text
 * handed over twice fills the field twice.
 */
function usePrefill(prefill, setValue, inputRef) {
  const handled = useRef(null);
  useEffect(() => {
    if (!prefill || handled.current === prefill) return;
    handled.current = prefill;
    setValue(prefill.text);
    inputRef.current?.focus();
  }, [prefill, setValue, inputRef]);
}

export default function QuestionPage({ auth, onNavigate, onOpenSection, prefill = null }) {
  const role = auth?.role || "lawyer";
  if (role === "student") return <StudentChat onNavigate={onNavigate} onOpenSection={onOpenSection} prefill={prefill} />;
  return <SingleAsk role={role} onNavigate={onNavigate} onOpenSection={onOpenSection} prefill={prefill} />;
}

/* ── Lawyer, judge and public: one answer ───────────────────────────────────────────────── */

function SingleAsk({ role, onNavigate, onOpenSection, prefill }) {
  const plain = role === "public";
  const report = useService();
  const speech = useSpeech();
  const idPrefix = useId().replace(/:/g, "");
  const [question, setQuestion] = useState("");
  const [asked, setAsked] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [result, setResult] = useState(null);
  const [hint, setHint] = useState("");
  const inputRef = useRef(null);
  const abortRef = useRef(null);
  const requestRef = useRef(0);
  const voice = useVoiceInput((text) => setQuestion((prev) => (prev ? `${prev} ${text}` : text)));
  usePrefill(prefill, setQuestion, inputRef);

  useEffect(() => () => abortRef.current?.abort(), []);

  async function ask(text) {
    const trimmed = text.trim();
    if (!trimmed) {
      setHint("Type a question first.");
      inputRef.current?.focus();
      return;
    }
    // Asking again replaces the request in flight; the field stays editable throughout.
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    const requestId = ++requestRef.current;
    setHint("");
    setLoading(true);
    setError(null);
    setResult(null);
    setAsked(trimmed);
    try {
      const data = await postAsk(trimmed, role, [], controller.signal);
      if (requestId !== requestRef.current) return;
      reportResponses(report, data);
      setResult(data);
    } catch (err) {
      if (err?.name === "AbortError" || requestId !== requestRef.current) return;
      const state = errorState(err);
      if (state.busy) report("busy");
      setError(state);
    } finally {
      if (requestId === requestRef.current) setLoading(false);
    }
  }

  function runExample(text) {
    setQuestion(text);
    ask(text);
  }

  const showEmpty = !loading && !error && !result;
  const examples = plain ? [{ label: null, questions: PUBLIC_EXAMPLES }] : EXAMPLES;

  return (
    <section className="work ask-page">
      <PageHeader
        title="Ask a question"
        purpose={
          plain
            ? "Plain-English answers about murder, other killings and self-defence, from real Supreme Court judgments. Other legal problems are outside this tool. General information, not legal advice."
            : "Answers are written only from the judgments retrieved for your question; each cited case is checked to be one of them."
        }
        aside={<ServiceChip />}
      />

      <form
        className="ask-form"
        onSubmit={(event) => {
          event.preventDefault();
          ask(question);
        }}
      >
        <label className="ask-label" htmlFor={`${idPrefix}-input`}>
          {plain ? "Your question" : "Legal research question"}
        </label>
        <textarea
          id={`${idPrefix}-input`}
          ref={inputRef}
          className="ask-input"
          value={question}
          rows={3}
          aria-describedby={hint ? `${idPrefix}-hint` : undefined}
          onChange={(event) => {
            setQuestion(event.target.value);
            if (hint) setHint("");
          }}
          onKeyDown={(event) => {
            if (event.key !== "Enter" || event.nativeEvent.isComposing) return;
            // U8: on the public form Enter asks and Shift+Enter adds a line; elsewhere Ctrl/Cmd+Enter asks.
            if (plain ? !event.shiftKey : event.ctrlKey || event.metaKey) {
              event.preventDefault();
              ask(question);
            }
          }}
          placeholder={
            plain
              ? "e.g. When is a person allowed to defend themselves or their family?"
              : "e.g. When does the right of private defence exceed reasonable force?"
          }
        />
        <div className="ask-form-row">
          <button className="btn-app" type="submit" aria-busy={loading}>
            {loading ? "Answering…" : "Ask"}
          </button>
          <VoiceButton supported={voice.supported} listening={voice.listening} onClick={voice.toggle} labelled={plain} />
          <span className="ask-form-hint ask-kbd">{plain ? "Enter to ask · Shift+Enter for a new line" : "Ctrl+Enter to ask"}</span>
        </div>
        {voice.supported && <PrivacyNote kind="voice" />}
        {hint && (
          <p id={`${idPrefix}-hint`} className="search-hint">
            {hint}
          </p>
        )}
        {voice.voiceError && <StatusLine level="notice">{voice.voiceError}</StatusLine>}
      </form>

      {showEmpty && (
        <div className="ask-empty">
          {examples.map((group) => (
            <div key={group.label || "examples"} className="ask-example-group">
              <p className="search-empty-label">{group.label || "Try an example"}</p>
              <ul className="example-list">
                {group.questions.map((q) => (
                  <li key={q}>
                    <button type="button" className="example-query" onClick={() => runExample(q)}>
                      {q}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      )}

      {loading && <WaitLine />}

      {error && (
        <div className="ask-error">
          <p className="ask-question">
            <span className="visually-hidden">Question: </span>
            {asked}
          </p>
          <ErrorNotice error={error} what="Ask" plain={plain} onRetry={() => ask(asked || question)} />
        </div>
      )}

      {result && !loading && (
        <AnswerBlock
          response={result}
          question={asked}
          showQuestion={question.trim() !== asked}
          plain={plain}
          student={false}
          idPrefix={idPrefix}
          onNavigate={onNavigate}
          onOpenSection={onOpenSection}
          speech={speech}
          focusOnArrival
        />
      )}

      {plain && <ImageExplain />}
    </section>
  );
}

/* ── Public: a photo of a document, explained ───────────────────────────────────────────── */

function ImageExplain() {
  const report = useService();
  const fileRef = useRef(null);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [lastFile, setLastFile] = useState(null);

  async function explain(file) {
    if (!file) return;
    const suffix = file.name.toLowerCase().split(".").pop();
    if (!IMAGE_TYPES.includes(suffix)) {
      setError({ message: "Choose a .jpg or .png photo.", busy: false, unreachable: false });
      return;
    }
    setLastFile(file);
    setLoading(true);
    setResult(null);
    setError(null);
    try {
      const data = await postImage(file);
      reportResponses(report, data);
      if (data.error) setError({ message: data.error, busy: false, unreachable: false });
      else setResult(data);
    } catch (err) {
      const state = errorState(err, "Image upload failed.");
      if (state.busy) report("busy");
      setError(state);
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="ask-image" aria-labelledby="ask-image-title">
      <h2 id="ask-image-title" className="block-title">
        Understand a document
      </h2>
      <p className="block-lede">
        Take a photo of a legal notice, FIR, affidavit or other printed document. We read the text and explain it in
        plain English.
      </p>
      <PrivacyNote kind="photo" />
      <input
        ref={fileRef}
        type="file"
        accept=".jpg,.jpeg,.png"
        className="visually-hidden"
        tabIndex={-1}
        aria-hidden="true"
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          explain(file);
        }}
      />
      <button type="button" className="btn-quiet" aria-busy={loading} disabled={loading} onClick={() => fileRef.current?.click()}>
        <Icon name="image" />
        {loading ? "Reading the photo…" : "Choose a photo (.jpg, .png)"}
      </button>
      {loading && (
        <p className="wait-line" role="status">
          Reading the text → Explaining it
        </p>
      )}
      {error && (
        <ErrorNotice error={error} what="Image explain" plain onRetry={lastFile ? () => explain(lastFile) : undefined} />
      )}
      {result && (
        <div className="ask-image-result">
          <p className="result-meta">
            <span>{result.filename}</span>
          </p>
          <SavedNote response={result} what="explanation" />
          <MarkdownText className="answer-text" text={result.explanation} />
          <p className="ask-disclaimer" role="note">
            General understanding only, not legal advice. For your own situation, talk to a qualified lawyer.
          </p>
        </div>
      )}
    </section>
  );
}

/* ── Student: a conversation ────────────────────────────────────────────────────────────── */

function StudentChat({ onNavigate, onOpenSection, prefill }) {
  const report = useService();
  const speech = useSpeech();
  const idPrefix = useId().replace(/:/g, "");
  const [turns, setTurns] = useState([]); // { question, answer, response?, image? }
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [pending, setPending] = useState("");
  const imageRef = useRef(null);
  const bottomRef = useRef(null);
  const inputRef = useRef(null);
  const voice = useVoiceInput((text) => setInput((prev) => (prev ? `${prev} ${text}` : text)));
  usePrefill(prefill, setInput, inputRef);

  useEffect(() => {
    if (turns.length > 0 || loading) {
      bottomRef.current?.scrollIntoView({ block: "end", behavior: prefersReducedMotion() ? "auto" : "smooth" });
    }
  }, [turns.length, loading]);

  async function send(text) {
    const trimmed = text.trim();
    if (!trimmed || loading) return;
    const history = turns.filter((t) => !t.image).map((t) => ({ question: t.question, answer: t.answer }));
    setLoading(true);
    setError(null);
    setPending(trimmed);
    setInput("");
    try {
      const data = await postAsk(trimmed, "student", history);
      reportResponses(report, data);
      setTurns((prev) => [...prev, { question: trimmed, answer: data.answer, response: data }]);
      setPending("");
    } catch (err) {
      const state = errorState(err);
      if (state.busy) report("busy");
      setError(state);
      // The question goes back into the field, so nothing typed is lost.
      setInput((current) => current || trimmed);
    } finally {
      setLoading(false);
    }
  }

  async function sendImage(file) {
    if (!file) return;
    const suffix = file.name.toLowerCase().split(".").pop();
    if (!IMAGE_TYPES.includes(suffix)) return;
    setLoading(true);
    setError(null);
    setPending(`Photo: ${file.name}`);
    try {
      const data = await postImage(file);
      reportResponses(report, data);
      setTurns((prev) => [
        ...prev,
        { question: `Photo: ${data.filename}`, answer: data.error || data.explanation || "No explanation was returned.", image: true },
      ]);
      setPending("");
    } catch (err) {
      const state = errorState(err, "Image upload failed.");
      if (state.busy) report("busy");
      setError(state);
    } finally {
      setLoading(false);
    }
  }

  function clear() {
    setTurns([]);
    setInput("");
    setError(null);
    setPending("");
    stopSpeaking();
    inputRef.current?.focus();
  }

  return (
    <section className="work ask-page ask-chat">
      <PageHeader
        title="Ask a question"
        purpose="A tutor for criminal law: ask, then ask follow-ups. Answers come from real judgments, with a note on why each point matters."
        aside={
          <>
            <ServiceChip />
            {turns.length > 0 && (
              <button type="button" className="btn-quiet btn-sm" onClick={clear}>
                Clear conversation
              </button>
            )}
          </>
        }
      />

      <div className="chat-log" role="log" aria-live="polite" aria-label="Conversation">
        {turns.length === 0 && !loading && (
          <div className="ask-empty">
            <p className="search-empty-label">Start with a question</p>
            <ul className="example-list">
              {STUDENT_EXAMPLES.map((q) => (
                <li key={q}>
                  <button type="button" className="example-query" onClick={() => send(q)}>
                    {q}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}

        {turns.map((turn, index) => {
          const last = index === turns.length - 1;
          const turnId = `${idPrefix}-t${index}`;
          return (
            <div key={turnId} className="chat-turn">
              {turn.response ? (
                <AnswerBlock
                  response={turn.response}
                  question={turn.question}
                  plain={false}
                  student
                  idPrefix={turnId}
                  onNavigate={onNavigate}
                  onOpenSection={onOpenSection}
                  speech={speech}
                />
              ) : (
                <article className="ask-answer">
                  <p className="ask-question">{turn.question}</p>
                  <div className="ask-answer-tools">
                    <ReadAloud id={turnId} text={turn.answer} activeId={speech.activeId} onToggle={speech.toggle} />
                  </div>
                  <MarkdownText className="answer-text" text={turn.answer} />
                </article>
              )}
              {last && !loading && (
                <div className="chat-followups">
                  <p className="search-empty-label">Ask a follow-up</p>
                  <ul className="chat-followup-list">
                    {STUDENT_FOLLOW_UPS.map((q) => (
                      <li key={q}>
                        <button type="button" className="chip-button" onClick={() => send(q)}>
                          {q}
                        </button>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          );
        })}

        {loading && (
          <div className="chat-turn">
            <p className="ask-question">{pending}</p>
            <WaitLine />
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      <form
        className="ask-form chat-form"
        onSubmit={(event) => {
          event.preventDefault();
          send(input);
        }}
      >
        {/* In the sticky form, not the log: below the log it would sit under the form, unseen. */}
        {error && <ErrorNotice error={error} what="Ask" onRetry={() => send(input)} />}
        <label className="visually-hidden" htmlFor={`${idPrefix}-input`}>
          Your question
        </label>
        <textarea
          id={`${idPrefix}-input`}
          ref={inputRef}
          className="ask-input"
          rows={2}
          value={input}
          onChange={(event) => setInput(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
              event.preventDefault();
              send(input);
            }
          }}
          placeholder="Ask a question, or ask about the answer above…"
        />
        <div className="ask-form-row">
          <button className="btn-app" type="submit" aria-busy={loading} disabled={!input.trim() && !loading}>
            {loading ? "Answering…" : "Send"}
          </button>
          <VoiceButton supported={voice.supported} listening={voice.listening} onClick={voice.toggle} labelled={false} />
          <input
            ref={imageRef}
            type="file"
            accept=".jpg,.jpeg,.png"
            className="visually-hidden"
            tabIndex={-1}
            aria-hidden="true"
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = "";
              sendImage(file);
            }}
          />
          <button
            type="button"
            className="btn-quiet"
            disabled={loading}
            onClick={() => imageRef.current?.click()}
            aria-label="Explain a photo of a document"
            title="Explain a photo of a document"
          >
            <Icon name="image" />
          </button>
          <span className="ask-form-hint">
            <span className="ask-kbd">Ctrl+Enter to send · </span>
            {CORPUS.judgments} judgments
          </span>
        </div>
        {voice.supported && <PrivacyNote kind="voice" />}
        <PrivacyNote kind="photo" />
        {voice.voiceError && <StatusLine level="notice">{voice.voiceError}</StatusLine>}
      </form>
    </section>
  );
}
