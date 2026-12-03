import { useCallback, useEffect, useState } from "react";
import { API_BASE } from "../api";

// Public, read-only data for the landing page (no sign-in): the mapping table (GET /mapping/all),
// two official text pairs (GET /mapping/detail) and the fixed showcase (GET /landing/showcase).
// Each source is independent: one that fails leaves the others, and its piece of the page falls
// back calmly (recorded counts from evidence.js, or a quiet note). Nothing here shows an error state.
const SOURCES = {
  mapping: "/mapping/all",
  detail302: "/mapping/detail/IPC/302",
  detail304: "/mapping/detail/IPC/304",
  showcase: "/landing/showcase",
};

async function getJson(path) {
  const response = await fetch(`${API_BASE}${path}`);
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return response.json();
}

export default function useLandingData() {
  const [state, setState] = useState(() =>
    Object.fromEntries(Object.keys(SOURCES).map((key) => [key, { status: "loading", data: null }]))
  );

  const load = useCallback((keys = Object.keys(SOURCES)) => {
    setState((prev) => ({ ...prev, ...Object.fromEntries(keys.map((k) => [k, { status: "loading", data: null }])) }));
    for (const key of keys) {
      getJson(SOURCES[key])
        .then((data) => setState((prev) => ({ ...prev, [key]: { status: "ready", data } })))
        .catch(() => setState((prev) => ({ ...prev, [key]: { status: "unavailable", data: null } })));
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  return { ...state, reload: load };
}

/** The one example on the sign-in panel: an official text with real changes (IPC 103 -> BNS 41:
 * "after sunset and before sunrise" for "by night", "or any explosive substance" added). Not IPC 303:
 * it was struck down in Mithu (1983), so "most of the precedent didn't change" would not hold for it. */
export const AUTH_PAIRS = ["103"];

export function useDetailPairs(sections) {
  const [pairs, setPairs] = useState(null);
  const key = sections.join(",");
  useEffect(() => {
    let alive = true;
    Promise.all(key.split(",").map((s) => getJson(`/mapping/detail/IPC/${encodeURIComponent(s)}`).catch(() => null)))
      .then((list) => {
        if (alive) setPairs(list.filter((d) => d && d.mapping && d.diff));
      });
    return () => {
      alive = false;
    };
  }, [key]);
  return pairs;
}
