// S8: set VITE_API_BASE at build time (e.g. https://api.example.org) for a deployment; the default
// is the local backend. A trailing slash is dropped so `${API_BASE}/path` stays well-formed.
export const API_BASE = (import.meta.env.VITE_API_BASE || "http://localhost:8000").replace(/\/+$/, "");
export const AUTH_EXPIRED_EVENT = "lexbridge:auth-expired";

export async function authFetch(url, options = {}) {
  let token = null;
  try {
    const raw = localStorage.getItem("auth");
    if (raw) {
      const parsed = JSON.parse(raw);
      token = parsed.token || parsed.access_token;
    }
  } catch {
    // Ignore JSON parse errors
  }

  const headers = new Headers(options.headers || {});
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(url, {
    ...options,
    headers,
  });
  // U6: a token that no longer validates (expired after 24 h, or the secret changed) gets a 401. App
  // listens for this event, clears the stored login and opens Sign in with "Your session expired".
  if (response.status === 401 && token) {
    window.dispatchEvent(new CustomEvent(AUTH_EXPIRED_EVENT));
  }
  return response;
}
