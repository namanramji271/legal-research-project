/**
 * One line explaining the BNS -> IPC query translation (backend query_translation.py).
 * `translations` is a list of {bns, ipc, title, note}; ipc is null for unmapped sections.
 * Renders nothing when the list is empty.
 */
export default function TranslationNote({ translations, action = "this search used" }) {
  const items = Array.isArray(translations) ? translations : [];
  if (items.length === 0) return null;

  const mapped = items.filter((t) => t.ipc);
  const unmapped = items.filter((t) => !t.ipc);
  const pairs = mapped
    .map((t) => `BNS ${t.bns} → IPC ${t.ipc}${t.title ? ` (${t.title})` : ""}.`)
    .join(" ");
  const used = mapped.map((t) => `IPC ${t.ipc}`).join(", ");
  const missing = unmapped.map((t) => `BNS ${t.bns}: no IPC mapping in this tool.`).join(" ");

  return (
    <p className="corpus-scope-note translation-note" role="note">
      {mapped.length > 0 && `${pairs} The judgments predate BNS, so ${action} ${used}.`}
      {mapped.length > 0 && unmapped.length > 0 && " "}
      {missing}
    </p>
  );
}
