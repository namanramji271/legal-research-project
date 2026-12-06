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
  const body = await readBody(response);
  // JSON {"detail": ...} from a route; else a short plain-text body (a middleware's answer).
  const detail = body && typeof body === "object" ? detailText(body.detail) : typeof body === "string" && body.length <= 200 ? body.trim() : "";
  const error = new Error(detail ? (body && typeof body === "object" ? detail : `${fallback}: ${detail}`) : `${fallback} (${response.status})`);
  error.status = response.status;
  error.busy = response.status === 503 && BUSY_DETAIL.test(detail);
  error.limited = response.status === 429;
  error.retryAfter = Number(response.headers?.get?.("Retry-After")) || null;
  return error;
}

// What fetch() rejects with when no response arrives: Chrome, Firefox, Safari, node.
const FETCH_FAILED = /failed to fetch|networkerror|load failed|network request failed|fetch failed/i;
export const UNREACHABLE_MESSAGE = "LexBridge did not answer.";

/** fetch() itself failed (backend not running, network down). Only that: a TypeError from a bug in
 * our own code ("Cannot read properties of undefined") and any 4xx/5xx answer are not "offline". */
export function isUnreachable(error) {
  if (error?.unreachable === true) return true;
  return error instanceof TypeError && FETCH_FAILED.test(String(error.message || ""));
}

/** The body as JSON when it parses, else as text; null when there is none (a 204). */
async function readBody(response) {
  if (response.status === 204 || response.status === 205) return null;
  if (typeof response.text !== "function") return response.json ? response.json().catch(() => null) : null;
  const text = await response.text().catch(() => "");
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

/** fetch through `doFetch` (authFetch in the app, a stub in tests). Resolves with the OK response;
 * rejects with an Error that has `.unreachable` when no answer came, else apiError()'s error with the
 * server's own message. */
export async function apiFetch(doFetch, url, init = {}, fallback = "The request failed") {
  let response;
  try {
    response = await doFetch(url, init);
  } catch (cause) {
    const error = new Error(UNREACHABLE_MESSAGE);
    error.unreachable = true;
    error.cause = cause;
    throw error;
  }
  if (!response.ok) throw await apiError(response, fallback);
  return response;
}

/** An OK response's JSON, or null for 204 No Content / an empty body (never parses nothing). */
export async function readJson(response) {
  const body = await readBody(response);
  return body && typeof body === "object" ? body : null;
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
