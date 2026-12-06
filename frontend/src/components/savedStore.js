// What the signed-in user has saved in My research (GET /research/saved), shared by every Save
// button: fetched once per sign-in, updated after each save and whenever My research changes.
import { useEffect, useSyncExternalStore } from "react";
import { API_BASE, authFetch } from "../api.js";
import { apiError } from "../apiErrors.js";
import { RESEARCH_PATHS, refKey, saveBody } from "../utils/research.js";

let state = { status: "idle", refs: {}, token: null };
const listeners = new Set();

function currentToken() {
  try {
    const parsed = JSON.parse(localStorage.getItem("auth") || "null");
    return parsed?.token || parsed?.access_token || null;
  } catch {
    return null;
  }
}

function set(next) {
  state = { ...state, ...next };
  listeners.forEach((listener) => listener());
}

/** Fetch the saved refs again (after My research removes or moves items, or a new sign-in). */
export async function refreshSaved() {
  const token = currentToken();
  if (!token) {
    set({ status: "idle", refs: {}, token: null });
    return;
  }
  set({ status: state.token === token ? state.status : "loading", token });
  try {
    const response = await authFetch(`${API_BASE}${RESEARCH_PATHS.saved}`);
    if (!response.ok) throw await apiError(response, "Loading saved items failed");
    const data = await response.json();
    if (currentToken() === token) set({ status: "ready", refs: data.refs || {} });
  } catch {
    if (currentToken() === token) set({ status: "error" });
  }
}

/** Save a target ({kind, docId, key, ipc, bns}) to the default folder; returns the saved item. */
export async function saveTarget(target) {
  const response = await authFetch(`${API_BASE}${RESEARCH_PATHS.items}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(saveBody(target)),
  });
  if (!response.ok) throw await apiError(response, "Saving failed");
  const { item } = await response.json();
  set({ refs: { ...state.refs, [item.ref_key]: { item_id: item.id, folder_id: item.folder_id } } });
  return item;
}

function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** {status, refs} for the signed-in user, loading on first use and after a change of user. */
export function useSaved() {
  const snapshot = useSyncExternalStore(subscribe, () => state);
  useEffect(() => {
    if (snapshot.status === "idle" || snapshot.token !== currentToken()) refreshSaved();
  }, [snapshot.status, snapshot.token]);
  return snapshot;
}

/** The saved entry ({item_id, folder_id}) for a target, or null. */
export function savedEntry(refs, target) {
  return refs[refKey(target)] || null;
}
