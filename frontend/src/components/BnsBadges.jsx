import { useState } from "react";

const WORDING_RETAINED = "wording retained";

/** A note worth showing as plain information: present, not a change, and not just "Wording retained". */
function infoNote(entry) {
  const note = entry.note?.trim();
  return !entry.changed && note && note.toLowerCase() !== WORDING_RETAINED ? note : null;
}

/**
 * Today's BNS equivalent of each IPC section a judgment cites (backend mapping.bns_equivalents).
 * `equivalents` is a list of {ipc, bns, title, changed, note}; bns is null when unmapped.
 * Mapped sections show as "IPC 302 → BNS 103(1)" badges. A real change gets a "changed" marker
 * and an informational note (e.g. IPC 300) an "i" marker; both show the note on hover and toggle
 * it as a line on click/tap. Unmapped sections are listed as plain text. Renders nothing when empty.
 */
export default function BnsBadges({ equivalents }) {
  const [openIpc, setOpenIpc] = useState(null);
  const items = Array.isArray(equivalents) ? equivalents : [];
  if (items.length === 0) return null;

  const mapped = items.filter((e) => e.bns);
  const unmapped = items.filter((e) => !e.bns);
  const open = mapped.find((e) => e.ipc === openIpc);
  const openNote = open && (open.changed ? open.note : infoNote(open));

  return (
    <div className="bns-badges" aria-label="BNS equivalents of the IPC sections cited">
      <ul className="bns-badge-list">
        {mapped.map((entry) => {
          const note = entry.changed ? entry.note : infoNote(entry);
          const isOpen = openIpc === entry.ipc;
          return (
            <li
              key={entry.ipc}
              className={`bns-badge${entry.changed ? " bns-badge-changed" : ""}`}
              title={entry.title || undefined}
            >
              <span className="bns-badge-text">
                IPC {entry.ipc} → BNS {entry.bns}
              </span>
              {note && (
                <button
                  type="button"
                  className={entry.changed ? "bns-marker bns-marker-changed" : "bns-marker bns-marker-info"}
                  title={note}
                  aria-expanded={isOpen}
                  aria-label={`${entry.changed ? "Changed in BNS" : "Note"}: IPC ${entry.ipc}. ${note}`}
                  onClick={() => setOpenIpc(isOpen ? null : entry.ipc)}
                >
                  {entry.changed ? "changed" : "i"}
                </button>
              )}
            </li>
          );
        })}
        {unmapped.length > 0 && (
          <li className="bns-unmapped">
            {unmapped.map((e) => `IPC ${e.ipc}`).join(", ")}
            <span className="bns-unmapped-hint"> (no BNS mapping in this tool)</span>
          </li>
        )}
      </ul>
      {openNote && (
        <p className="bns-note" role="note">
          IPC {open.ipc} → BNS {open.bns}: {openNote}
        </p>
      )}
    </div>
  );
}
