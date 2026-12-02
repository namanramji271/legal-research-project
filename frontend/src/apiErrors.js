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

/** An Error for a non-OK response: `.status`, `.busy` (Gemini busy or out of quota). */
export async function apiError(response, fallback) {
  const body = await response.json().catch(() => null);
  const detail = detailText(body?.detail);
  const error = new Error(detail || `${fallback} (${response.status})`);
  error.status = response.status;
  error.busy = response.status === 503 && BUSY_DETAIL.test(detail);
  return error;
}

/** fetch() itself failed (backend not running, network down). */
export function isUnreachable(error) {
  return error instanceof TypeError;
}

/** Plain state for a caught error: { message, busy, unreachable }. */
export function errorState(error, fallback = "Something went wrong.") {
  return {
    message: error?.message || fallback,
    busy: Boolean(error?.busy),
    unreachable: isUnreachable(error),
  };
}
