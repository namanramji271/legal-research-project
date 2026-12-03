import { API_BASE, authFetch } from "../api";

// The sign-in and sign-up calls, moved unchanged from LoginPage.jsx / SignupPage.jsx (Phase 2 changes
// only the screens): same endpoints, payloads, error parsing and localStorage "auth" record.

export class AuthError extends Error {
  constructor(message, fields = {}) {
    super(message);
    this.fields = fields; // { username?, password?, general? }
  }
}

function saveAuth(data) {
  const authData = {
    ...data,
    token: data.access_token,
  };
  localStorage.setItem("auth", JSON.stringify(authData));
  return authData;
}

export async function logIn(username, password) {
  const response = await fetch(`${API_BASE}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      username,
      password,
    }),
  });

  const data = await response.json().catch(() => null);

  if (!response.ok) {
    throw new AuthError(data?.detail || "Invalid username or password");
  }
  return saveAuth(data);
}

export async function signUp(username, password, role) {
  const response = await fetch(`${API_BASE}/auth/signup`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      username,
      password,
      role,
    }),
  });

  const data = await response.json().catch(() => null);

  if (!response.ok) {
    const fields = {};
    if (Array.isArray(data?.detail)) {
      let matched = false;
      for (const item of data.detail) {
        const loc = item?.loc || [];
        const msg = item?.msg || item?.message || "Validation error";
        if (loc.includes("password")) {
          fields.password = msg;
          matched = true;
        } else if (loc.includes("username")) {
          fields.username = msg;
          matched = true;
        }
      }
      if (!matched) {
        fields.general = data.detail.map((e) => e.msg || e.message).join(", ");
      }
    } else if (typeof data?.detail === "string") {
      const detail = data.detail;
      if (detail.toLowerCase().includes("password") || detail.toLowerCase().includes("character")) {
        fields.password = detail;
      } else if (detail.toLowerCase().includes("username")) {
        fields.username = detail;
      } else {
        fields.general = detail;
      }
    } else {
      fields.general = "Signup failed. Please try again.";
    }
    throw new AuthError(fields.general || fields.username || fields.password, fields);
  }
  return saveAuth(data);
}

/** PATCH /auth/role: change the signed-in user's own role; stores and returns the new login. */
export async function changeRole(role) {
  const response = await authFetch(`${API_BASE}/auth/role`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ role }),
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(typeof data?.detail === "string" ? data.detail : "Couldn’t change the role.");
  return saveAuth(data);
}

/** A network failure (backend not running) reads better as a plain cause and next step. */
export function describeFailure(error, fallback) {
  if (error instanceof TypeError) {
    return "Can’t reach the LexBridge server. Check that the backend is running, then try again.";
  }
  return error?.message || fallback;
}
