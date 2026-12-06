import { useState } from "react";
import { OPEN_RESEARCH_EVENT } from "../utils/research.js";
import Icon from "./Icon.jsx";
import { saveTarget, savedEntry, useSaved } from "./savedStore.js";

/**
 * Save to My research (feat/my-research). `target`: {kind: "judgment"|"paragraph"|"mapping", docId,
 * key, ipc, bns}. Not saved: "Save" adds it to the default folder. Saved: "Saved" (pressed) opens My
 * research at the item; a second press never deletes it, so a note is never lost by accident.
 * `what` names the thing for screen readers ("this paragraph", "this judgment").
 */
export default function SaveButton({ target, what = "this", className = "", label = "Save" }) {
  const { refs } = useSaved();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const entry = savedEntry(refs, target);

  async function onClick() {
    if (entry) {
      window.dispatchEvent(new CustomEvent(OPEN_RESEARCH_EVENT, { detail: { folderId: entry.folder_id, itemId: entry.item_id } }));
      return;
    }
    setBusy(true);
    setFailed(false);
    try {
      await saveTarget(target);
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <button
        type="button"
        className={`result-action save-button${entry ? " is-saved" : ""}${className ? ` ${className}` : ""}`}
        aria-pressed={Boolean(entry)}
        aria-label={entry ? `Saved: open ${what} in My research` : `Save ${what} to My research`}
        disabled={busy}
        onClick={onClick}
      >
        <Icon name={entry ? "saved" : "bookmark"} />
        <span>{busy ? "Saving…" : entry ? "Saved" : label}</span>
      </button>
      {failed && (
        <span className="save-failed" role="alert">
          Could not save. Try again.
        </span>
      )}
    </>
  );
}
