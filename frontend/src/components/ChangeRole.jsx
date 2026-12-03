import { useId, useState } from "react";
import Popover from "./Popover.jsx";
import StatusLine from "./StatusLine.jsx";
import { ROLE_CARDS } from "../auth/roles.js";

/**
 * "Change role" in the sidebar account area (fix/legal-trust, audit U1). PATCH /auth/role through
 * App's onChangeRole; the app then opens the new role's landing page. Roles stay self-declared and
 * unverified, as at sign-up. The popover is keyed on the role by its parent, so it closes after a change.
 */
export default function ChangeRole({ currentRole, onChangeRole, inSheet = false }) {
  const id = useId();
  const [choice, setChoice] = useState(currentRole);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function save(event) {
    event.preventDefault();
    if (!choice || choice === currentRole || saving) return;
    setSaving(true);
    setError("");
    try {
      await onChangeRole(choice);
    } catch (err) {
      setError(err?.message || "Couldn’t change the role. Try again.");
      setSaving(false);
    }
  }

  return (
    <Popover
      title="Change role"
      placement={inSheet ? "inline" : "side"}
      triggerClassName="sidebar-quiet-link sidebar-change-role"
      triggerContent="Change role"
      mountOnOpen
    >
      <form className="role-change" onSubmit={save}>
        <fieldset className="role-change-set">
          <legend className="visually-hidden">Role</legend>
          {ROLE_CARDS.map((card) => (
            <label key={card.value} className="role-change-option">
              <input
                type="radio"
                name={`${id}-role`}
                value={card.value}
                checked={choice === card.value}
                onChange={() => setChoice(card.value)}
              />
              <span>
                <strong>{card.label}</strong>
                {card.value === currentRole && <span className="role-change-current"> (current)</span>}
                <span className="role-change-meaning">{card.meaning}</span>
              </span>
            </label>
          ))}
        </fieldset>
        <p className="role-change-note">Roles are self-declared, not verified. The pages you can open change with it.</p>
        {error && (
          <div role="alert">
            <StatusLine level="error" word="Not changed.">
              {error}
            </StatusLine>
          </div>
        )}
        <button type="submit" className="btn-app btn-sm role-change-save" disabled={saving || choice === currentRole}>
          {saving ? "Saving…" : "Save role"}
        </button>
      </form>
    </Popover>
  );
}
