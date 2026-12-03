import { useEffect, useId, useRef, useState } from "react";
import AuthVisual from "../auth/AuthVisual.jsx";
import { ROLE_CARDS } from "../auth/roles.js";
import Icon from "../components/Icon.jsx";
import StatusLine from "../components/StatusLine.jsx";
import { AuthError, describeFailure, logIn, signUp } from "./authRequests.js";
import "../auth/auth.css";

// Limits the backend enforces on NEW accounts (auth.py SignupRequest, fix/security S5), checked as
// you type. Sign-in checks only that something was typed, so older accounts keep working.
const USERNAME_MIN = 3;
const USERNAME_MAX = 50;
const USERNAME_CHARS = /^[a-z0-9._-]*$/i;
const PASSWORD_MIN = 10;
const PASSWORD_MAX = 128;

function checkUsername(value, mode) {
  const v = value.trim();
  if (!v) return "Enter a username.";
  if (mode !== "signup") return "";
  if (!USERNAME_CHARS.test(v)) return "Use only letters, numbers, dots, underscores and hyphens (no spaces).";
  if (v.length < USERNAME_MIN) return `At least ${USERNAME_MIN} characters (${v.length} so far).`;
  if (v.length > USERNAME_MAX) return `At most ${USERNAME_MAX} characters.`;
  return "";
}

function checkPassword(value, mode) {
  if (!value) return "Enter a password.";
  if (mode === "signup" && value.length < PASSWORD_MIN) {
    return `At least ${PASSWORD_MIN} characters (${value.length} so far).`;
  }
  if (mode === "signup" && value.length > PASSWORD_MAX) return `At most ${PASSWORD_MAX} characters.`;
  return "";
}

function Field({ id, label, error, hint, ok, children }) {
  return (
    <div className={`au-field${error ? " has-error" : ""}`}>
      <label htmlFor={id} className="au-label">
        {label}
      </label>
      {children}
      <p id={`${id}-msg`} className={`au-msg${error ? " is-error" : ok ? " is-ok" : ""}`}>
        {error ? (
          <>
            <span className="status-mark status-mark-error" aria-hidden="true">!</span>
            {error}
          </>
        ) : ok ? (
          <>
            <Icon name="check" className="au-msg-icon" />
            {ok}
          </>
        ) : (
          hint
        )}
      </p>
    </div>
  );
}

/**
 * Sign in and create account (shape-plan 1.2, inventory "Sign in / sign up restyle"): a split layout,
 * the interactive IPC -> BNS panel on one side and the form on the other. One form serves both modes,
 * switched in place; role cards appear for sign-up. Validation runs as you type once a field has been
 * left (or after a submit attempt); Enter submits. The API calls are unchanged (authRequests.js).
 */
export default function AuthPage({ mode, onModeChange, onBack, onLogin, pendingLookup, notice = "" }) {
  const id = useId();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  // U1: no role is preselected; sign-up needs an explicit choice (a layperson must not become "Lawyer" by default).
  const [role, setRole] = useState(null);
  const [roleTouched, setRoleTouched] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [touched, setTouched] = useState({ username: false, password: false });
  const [serverErrors, setServerErrors] = useState({});
  const [generalError, setGeneralError] = useState("");
  const [loading, setLoading] = useState(false);
  const usernameRef = useRef(null);
  const isSignup = mode === "signup";

  useEffect(() => {
    usernameRef.current?.focus({ preventScroll: true });
  }, []);

  function switchMode(next) {
    if (next === mode || loading) return;
    setTouched({ username: false, password: false });
    setRoleTouched(false);
    setServerErrors({});
    setGeneralError("");
    onModeChange(next);
  }

  const usernameProblem = checkUsername(username, mode);
  const passwordProblem = checkPassword(password, mode);
  const usernameError = serverErrors.username || (touched.username ? usernameProblem : "");
  const passwordError = serverErrors.password || (touched.password ? passwordProblem : "");
  const roleError = isSignup && roleTouched && !role ? "Choose the role that fits you." : "";

  async function handleSubmit(event) {
    event.preventDefault();
    if (loading) return;
    setTouched({ username: true, password: true });
    setRoleTouched(true);
    setServerErrors({});
    setGeneralError("");
    if (usernameProblem || passwordProblem) {
      document.getElementById(usernameProblem ? `${id}-username` : `${id}-password`)?.focus();
      return;
    }
    if (isSignup && !role) {
      document.querySelector(`input[name="${id}-role"]`)?.focus();
      return;
    }
    setLoading(true);
    try {
      const authData = isSignup
        ? await signUp(username.trim(), password, role)
        : await logIn(username.trim(), password);
      onLogin(authData);
    } catch (error) {
      if (error instanceof AuthError && isSignup) {
        setServerErrors({ username: error.fields.username, password: error.fields.password });
        if (error.fields.general) setGeneralError(error.fields.general);
      } else {
        setGeneralError(describeFailure(error, isSignup ? "Failed to create account." : "Failed to log in."));
      }
      setLoading(false);
    }
  }

  const describedUser = `${id}-username-msg`;
  const describedPass = `${id}-password-msg`;

  return (
    <div className="au">
      <AuthVisual onBack={onBack} />

      <main className="au-main">
        <div className="au-panel">
          <div className="au-switch" role="group" aria-label="Account">
            <span className={`au-switch-thumb is-${mode}`} aria-hidden="true" />
            <button type="button" className="au-switch-btn" aria-pressed={!isSignup} onClick={() => switchMode("login")}>
              Sign in
            </button>
            <button type="button" className="au-switch-btn" aria-pressed={isSignup} onClick={() => switchMode("signup")}>
              Create account
            </button>
          </div>

          <h1 className="au-title" key={mode}>
            {isSignup ? "Create your account" : "Welcome back"}
          </h1>
          <p className="au-lede">
            {isSignup
              ? "Pick the role that fits you; it decides which tools open. Roles are self-declared, not verified, and you can change yours later from the account menu."
              : "Sign in to search the judgments, ask questions and look up any section."}
          </p>

          {notice && (
            <div role="status">
              <StatusLine level="notice" word={notice} />
            </div>
          )}

          {pendingLookup && (
            <StatusLine level="notice" word="After you sign in:">
              {pendingLookup.code} {pendingLookup.section} opens on the IPC ↔ BNS page.
            </StatusLine>
          )}

          <form className="au-form" onSubmit={handleSubmit} noValidate aria-busy={loading}>
            <Field
              id={`${id}-username`}
              label="Username"
              error={usernameError}
              hint={isSignup ? `${USERNAME_MIN}–${USERNAME_MAX} letters, numbers, dots, underscores or hyphens; saved in lower case.` : " "}
              ok={isSignup && touched.username && !usernameProblem ? "Looks good." : ""}
            >
              <input
                id={`${id}-username`}
                ref={usernameRef}
                className="au-input"
                type="text"
                value={username}
                onChange={(event) => {
                  setUsername(event.target.value);
                  setServerErrors((e) => ({ ...e, username: undefined }));
                }}
                onBlur={() => setTouched((t) => ({ ...t, username: true }))}
                autoComplete="username"
                autoCapitalize="none"
                spellCheck="false"
                aria-invalid={Boolean(usernameError)}
                aria-describedby={describedUser}
              />
            </Field>

            <Field
              id={`${id}-password`}
              label="Password"
              error={passwordError}
              hint={isSignup ? `At least ${PASSWORD_MIN} characters, not a common password.` : " "}
              ok={isSignup && touched.password && !passwordProblem ? "Long enough." : ""}
            >
              <div className="au-password">
                <input
                  id={`${id}-password`}
                  className="au-input"
                  type={showPassword ? "text" : "password"}
                  value={password}
                  onChange={(event) => {
                    setPassword(event.target.value);
                    setServerErrors((e) => ({ ...e, password: undefined }));
                  }}
                  onBlur={() => setTouched((t) => ({ ...t, password: true }))}
                  autoComplete={isSignup ? "new-password" : "current-password"}
                  aria-invalid={Boolean(passwordError)}
                  aria-describedby={describedPass}
                />
                <button
                  type="button"
                  className="au-reveal"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-pressed={showPassword}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  aria-controls={`${id}-password`}
                >
                  <Icon name={showPassword ? "eye-off" : "eye"} />
                </button>
              </div>
            </Field>

            <div className={`au-roles-wrap${isSignup ? " is-open" : ""}`} aria-hidden={!isSignup}>
              <div className="au-roles-inner">
                <fieldset
                  className={`au-roles${roleError ? " has-error" : ""}`}
                  disabled={!isSignup}
                  aria-describedby={`${id}-role-msg`}
                >
                  <legend className="au-label">I am a…</legend>
                  <div className="au-role-grid">
                    {ROLE_CARDS.map((card) => (
                      <label key={card.value} className={`au-role${role === card.value ? " is-selected" : ""}`}>
                        <input
                          type="radio"
                          name={`${id}-role`}
                          value={card.value}
                          checked={role === card.value}
                          onChange={() => setRole(card.value)}
                          required={isSignup}
                          className="au-role-radio"
                        />
                        <span className="au-role-head">
                          <span className="au-role-name">{card.label}</span>
                          <span className="au-role-tick" aria-hidden="true">
                            <Icon name="check" />
                          </span>
                        </span>
                        <span className="au-role-meaning">{card.meaning}</span>
                        <span className="au-role-opens">
                          <span className="visually-hidden">Opens: </span>
                          {card.opens.join(" · ")}
                        </span>
                      </label>
                    ))}
                  </div>
                  <p id={`${id}-role-msg`} className={`au-msg${roleError ? " is-error" : ""}`}>
                    {roleError ? (
                      <>
                        <span className="status-mark status-mark-error" aria-hidden="true">!</span>
                        {roleError}
                      </>
                    ) : (
                      "Required. Public gets plain-English answers; Lawyer and Judge get case search."
                    )}
                  </p>
                </fieldset>
              </div>
            </div>

            {generalError && (
              <div role="alert">
                <StatusLine level="error" word={isSignup ? "Couldn’t create the account." : "Couldn’t sign in."}>
                  {generalError}
                </StatusLine>
              </div>
            )}

            <button className="au-submit" type="submit" disabled={loading}>
              {loading ? (
                <>
                  <span className="button-spinner" aria-hidden="true" />
                  {isSignup ? "Creating account…" : "Signing in…"}
                </>
              ) : isSignup ? (
                "Create account"
              ) : (
                "Sign in"
              )}
            </button>
          </form>

          <p className="au-alt">
            {isSignup ? "Already have an account? " : "New here? "}
            <button type="button" className="au-link" onClick={() => switchMode(isSignup ? "login" : "signup")}>
              {isSignup ? "Sign in" : "Create an account"}
            </button>
          </p>
        </div>
      </main>
    </div>
  );
}
