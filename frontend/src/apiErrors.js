// One reading of a failed API response for the research pages (shape-plan 2.1 Error level).
// A Gemini-backed route that has no saved answer and cannot reach the service answers
// 503 "The answer service is busy or out of quota; try again later." (backend gemini.py); that one
// case is "busy" and gets the calm busy state. Other 503s (e.g. OCR not installed) stay ordinary errors.

const BUSY_DETAIL = /answer service is busy/i;

function detailText(detail) {
  if (!detail) return "";
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => d?.msg || d?.detail || String(d)).join("; ");
  return String(detail);
}

/** An Error for a non-OK response: `.status`, `.busy` (Gemini busy or out of quota), `.limited`
 * (429: too many requests, or the daily limit for new answers; the detail is already calm, user-facing
 * text from ratelimit.py, and `.retryAfter` is the server's Retry-After in seconds). */
export async function apiError(response, fallback) {
  const body = await response.json().catch(() => null);
  const detail = detailText(body?.detail);
  const error = new Error(detail || `${fallback} (${response.status})`);
  error.status = response.status;
  error.busy = response.status === 503 && BUSY_DETAIL.test(detail);
  error.limited = response.status === 429;
  error.retryAfter = Number(response.headers?.get?.("Retry-After")) || null;
  return error;
}

/** fetch() itself failed (backend not running, network down). */
export function isUnreachable(error) {
  return error instanceof TypeError;
}

/** Plain state for a caught error: { message, busy, limited, retryAfter, unreachable }. */
export function errorState(error, fallback = "Something went wrong.") {
  return {
    message: error?.message || fallback,
    busy: Boolean(error?.busy),
    limited: Boolean(error?.limited),
    retryAfter: Number(error?.retryAfter) > 0 ? Number(error.retryAfter) : null,
    unreachable: isUnreachable(error),
  };
}

/** "in about 40 seconds" / "in about 3 minutes" / "in about 9 hours" for a Retry-After in seconds. */
export function waitText(seconds) {
  const s = Math.max(1, Math.round(Number(seconds) || 0));
  if (s < 90) return `in about ${s} second${s === 1 ? "" : "s"}`;
  const m = Math.round(s / 60);
  if (m < 90) return `in about ${m} minute${m === 1 ? "" : "s"}`;
  const h = Math.round(s / 3600);
  return `in about ${h} hour${h === 1 ? "" : "s"}`;
}
