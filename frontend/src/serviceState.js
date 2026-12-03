import { createContext, useContext } from "react";

/**
 * Honest service state for the session (shape-plan 1.3 "Service chip", F4). The app only knows what
 * responses have already told it: a saved answer (`answer_source: "cache"`) or a 503 "busy". It never
 * claims a live quota count. A saved answer clears "busy"; a fresh Gemini answer clears both; a reload clears both.
 * Provider and chip: components/ServiceStatus.jsx.
 */
export const ServiceContext = createContext({ state: { cached: false, busy: false }, report: () => {} });

/** report(kind): "cache" (a saved answer was served), "fresh" (Gemini answered now), "busy" (503 busy). */
export function useService() {
  return useContext(ServiceContext).report;
}

/** Report Gemini-backed responses: any saved item -> "cache", otherwise "fresh". */
export function reportResponses(report, items) {
  const list = (Array.isArray(items) ? items : [items]).filter(Boolean);
  if (list.length === 0) return;
  report(list.some((item) => item.answer_source === "cache") ? "cache" : "fresh");
}
