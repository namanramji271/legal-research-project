import { useCallback, useContext, useMemo, useState } from "react";
import { waitText } from "../apiErrors.js";
import { ServiceContext } from "../serviceState.js";
import Icon from "./Icon.jsx";
import Popover from "./Popover.jsx";
import StatusLine from "./StatusLine.jsx";
import { OFFICIAL } from "../evidence.js";

export function ServiceProvider({ children }) {
  const [state, setState] = useState({ cached: false, busy: false });
  // kind: "cache" (a saved answer was served), "fresh" (Gemini answered now), "busy" (503 busy).
  const report = useCallback((kind) => {
    setState((prev) => {
      const next =
        // Any successful response (saved or fresh) clears "busy": the chip must not sit beside a good answer.
        kind === "busy" ? { ...prev, busy: true } : kind === "cache" ? { cached: true, busy: false } : { cached: false, busy: false };
      return next.cached === prev.cached && next.busy === prev.busy ? prev : next;
    });
  }, []);
  const value = useMemo(() => ({ state, report }), [state, report]);
  return <ServiceContext.Provider value={value}>{children}</ServiceContext.Provider>;
}

/** The chip(s) for the PageHeader slot; nothing until a response has said something. */
export function ServiceChip() {
  const { state } = useContext(ServiceContext);
  if (!state.cached && !state.busy) return null;
  return (
    <div className="service-chips">
      {state.busy && (
        <Popover
          title="AI service busy"
          triggerClassName="service-chip service-chip-busy"
          triggerContent={
            <>
              <span className="status-mark status-mark-error" aria-hidden="true">!</span>
              AI service busy
            </>
          }
        >
          <p>
            The answer service (Gemini, free tier: 5 requests a minute, 20 a day) is busy or out of quota. Saved
            answers still work; new summaries may fail until it resets.
          </p>
          <p>Search and IPC ↔ BNS mapping don&apos;t use it.</p>
        </Popover>
      )}
      {state.cached && (
        <Popover
          title="Saved answers in use"
          triggerClassName="service-chip"
          triggerContent={
            <>
              <Icon name="info" />
              Saved answers in use
            </>
          }
        >
          <p>
            Some answers on this page were saved earlier and are being reused. Each one is labelled with the date it was
            generated.
          </p>
        </Popover>
      )}
    </div>
  );
}

function generatedDate(response) {
  const generated = response?.cached_at ? new Date(response.cached_at) : null;
  return generated && !Number.isNaN(generated.getTime())
    ? generated.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })
    : null;
}

/** Notice "Saved summary · generated 30 Nov 2026" next to an item served from the cache. */
export function SavedNote({ response, what = "summary" }) {
  if (response?.answer_source !== "cache") return null;
  const date = generatedDate(response);
  return (
    <StatusLine level="notice" word={`Saved ${what}`} className="saved-note">
      {date ? `· generated ${date}` : "· generated earlier"}
    </StatusLine>
  );
}

/**
 * Where to get real help (fix/legal-trust, audit U2/U4): free legal aid from NALSA (helpline 15100,
 * listed on nalsa.gov.in and allocated by the Department of Telecommunications) or the District Legal
 * Services Authority. Shown to the public role when the tool cannot answer.
 */
export function HelpLine() {
  return (
    <p className="help-line">
      Need help with a real situation? Call the free legal aid helpline <strong>{OFFICIAL.nalsaPhone}</strong> (National
      Legal Services Authority), or contact your District Legal Services Authority.{" "}
      <a href={OFFICIAL.nalsaUrl} target="_blank" rel="noopener noreferrer">
        nalsa.gov.in
      </a>
    </p>
  );
}

/**
 * Error level in place of the missing content, always with a way forward (shape-plan 2.1, 2.5).
 * `error` is errorState(): busy -> the calm "AI service busy" wording; unreachable -> "offline" in
 * plain words (U9). `plain` (public role) drops "quota" and "saved answers" and adds where to get help.
 */
export function ErrorNotice({ error, onRetry, what = "This request", retryLabel = "Try again", extra = null, plain = false }) {
  if (!error) return null;
  let word = "Error.";
  let text = error.message;
  let level = "error";
  if (error.limited) {
    // 429 (ratelimit.py): a calm Notice, not an error. The server's text says what to do and its
    // Retry-After (exposed by CORS in main.py) says when.
    word = "Please wait.";
    level = "notice";
    text = error.retryAfter ? `${error.message} Ready again ${waitText(error.retryAfter)}.` : error.message;
  } else if (error.busy) {
    word = plain ? "Can’t answer right now." : "AI service busy.";
    text = plain
      ? "Our answer service is busy. Please try again in a while."
      : "The answer service is busy or out of quota; try again later. Questions asked before still show their saved answers.";
  } else if (error.unreachable) {
    word = "LexBridge is offline.";
    text = `${what} isn’t available because LexBridge isn’t responding right now. Please try again in a few minutes.`;
  }
  return (
    <StatusLine
      level={level}
      word={word}
      as="div"
      className="error-notice"
      action={
        onRetry || extra ? (
          <span className="error-notice-actions">
            {onRetry && (
              <button type="button" className="btn-quiet btn-sm" onClick={onRetry}>
                {retryLabel}
              </button>
            )}
            {extra}
          </span>
        ) : null
      }
    >
      <span role={error.limited ? "status" : "alert"}>{text}</span>
      {plain && (error.busy || error.limited || error.unreachable) && <HelpLine />}
    </StatusLine>
  );
}
