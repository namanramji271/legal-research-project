import { useCallback, useContext, useMemo, useState } from "react";
import { ServiceContext } from "../serviceState.js";
import Icon from "./Icon.jsx";
import Popover from "./Popover.jsx";
import StatusLine from "./StatusLine.jsx";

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
 * Error level in place of the missing content, always with a way forward (shape-plan 2.1, 2.5).
 * `error` is errorState(): busy -> the calm "AI service busy" wording; unreachable -> backend hint.
 */
export function ErrorNotice({ error, onRetry, what = "This request", retryLabel = "Try again", extra = null }) {
  if (!error) return null;
  let word = "Error.";
  let text = error.message;
  if (error.busy) {
    word = "AI service busy.";
    text = "The answer service is busy or out of quota; try again later. Saved answers still work.";
  } else if (error.unreachable) {
    word = "Service unreachable.";
    text = `${what} could not reach the backend. Check that it is running, then try again.`;
  }
  return (
    <StatusLine
      level="error"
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
      <span role="alert">{text}</span>
    </StatusLine>
  );
}
