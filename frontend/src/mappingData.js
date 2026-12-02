import { useCallback, useEffect, useState } from "react";
import { API_BASE } from "./api.js";

// GET /mapping/all, read once per page load and shared by the IPC <-> BNS overview and Ctrl+K.
// The same source as the landing box: rows, collisions (computed by section_texts.collisions)
// and stored unmapped sections. Nothing here hard-codes a section number.

let cached = null; // { status: "ready", data } once loaded
let pending = null;

function load() {
  if (!pending) {
    pending = fetch(`${API_BASE}/mapping/all`)
      .then((response) => {
        if (!response.ok) throw new Error(`The mapping table could not be loaded (${response.status}).`);
        return response.json();
      })
      .then((data) => {
        cached = { status: "ready", data, error: null };
        return cached;
      })
      .catch((error) => {
        pending = null; // a later reload tries again
        throw error;
      });
  }
  return pending;
}

/** { status: "loading" | "ready" | "error", data, error, reload } */
export function useMappingAll() {
  const [state, setState] = useState(() => cached || { status: "loading", data: null, error: null });

  const fetchIt = useCallback(() => {
    if (cached) {
      setState(cached);
      return;
    }
    setState({ status: "loading", data: null, error: null });
    load()
      .then((next) => setState(next))
      .catch((error) => setState({ status: "error", data: null, error }));
  }, []);

  useEffect(() => {
    if (!cached) fetchIt();
  }, [fetchIt]);

  return { ...state, reload: fetchIt };
}

/** Collisions by number: { "34": { number, IPC: {section, title}, BNS: {section, title} } }. */
export function collisionMap(data) {
  return Object.fromEntries((data?.collisions || []).map((c) => [String(c.number).toUpperCase(), c]));
}

/** "IPC 302", "bns 103(1)", "s. 304a" -> { code | null, section }. */
export function parseSectionInput(text) {
  const value = String(text || "").trim().toUpperCase();
  const match = /^(IPC|BNS)?\s*(?:SECTION|SEC\.?|S\.)?\s*(\d{1,3}[A-Z]?(?:\(\d+\))?)$/.exec(value.replace(/\s+/g, " "));
  if (!match) return null;
  return { code: match[1] || null, section: match[2] };
}
