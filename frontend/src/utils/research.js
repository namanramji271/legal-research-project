// My research (feat/my-research): request paths, the saved-item key (the same as the backend's
// research.ref_key), titles by role, links, folder-name checks, counts and the memo file name.
// Pure functions, tested by node --test (research.test.js). API: backend/research.py.

import { shortCaseTitle } from "./caseName.js";
import { readerHash } from "./readerLink.js";

export const FOLDER_NAME_MAX = 80;
export const FOLDERS_MAX = 20; // the default folder included (backend research.MAX_FOLDERS)
export const NOTE_MAX = 2000;
export const EMPTY_TEXT = "Nothing saved yet. Use Save in a judgment or the IPC ↔ BNS page.";
export const EMPTY_FOLDER_TEXT = "Nothing in this folder yet.";
export const MOVED_NOTE = "This paragraph may have moved; check the judgment.";
export const GONE_NOTE = "This judgment is not in the collection now.";
export const KIND_LABELS = { judgment: "Judgment", paragraph: "Paragraph", mapping: "IPC ↔ BNS" };
// Sent by a "Saved" button to open My research at that item (App.jsx listens).
export const OPEN_RESEARCH_EVENT = "lexbridge:open-research";

const DOC_ID = /^[A-Za-z0-9_]{1,64}$/;

export const RESEARCH_PATHS = {
  folders: "/research/folders",
  saved: "/research/saved",
  items: "/research/items",
  folder: (id) => `/research/folders/${Number(id)}`,
  item: (id) => `/research/items/${Number(id)}`,
  exportFolder: (id, format) => `/research/folders/${Number(id)}/export?format=${format === "txt" ? "txt" : "docx"}`,
};

/** The key a saved item is known by: "judgment:<doc>", "paragraph:<doc>#<key>", "mapping:<IPC>|<BNS>". */
export function refKey({ kind, docId = null, key = null, ipc = null, bns = null }) {
  if (kind === "judgment") return `judgment:${docId}`;
  if (kind === "paragraph") return `paragraph:${docId}#${key}`;
  return `mapping:${String(ipc || "").toUpperCase()}|${String(bns || "").toUpperCase()}`;
}

/** The POST /research/items body for a save button's target. */
export function saveBody({ kind, docId = null, key = null, ipc = null, bns = null }) {
  if (kind === "mapping") return { kind, ipc, bns };
  return kind === "paragraph" ? { kind, doc_id: docId, key } : { kind, doc_id: docId };
}

/** What an item is called. Public: no party names, as in the reader's heading. */
export function itemTitle(item, role) {
  if (item?.kind === "mapping") {
    const line = `IPC ${item.ipc} → BNS ${item.bns}`;
    return item.mapping_title ? `${line}: ${item.mapping_title}` : line;
  }
  if (!item?.available || !item?.title || role === "public") {
    return item?.year ? `A Supreme Court judgment, decided ${item.year}` : "A Supreme Court judgment";
  }
  return shortCaseTitle(item.title) || item.title;
}

/** The reader link for a judgment or paragraph item (null for a mapping, or a judgment that is gone). */
export function itemHref(item) {
  if (!item || item.kind === "mapping" || !item.available || !DOC_ID.test(String(item.doc_id || ""))) return null;
  return readerHash({ docId: item.doc_id, key: item.kind === "paragraph" && !item.moved ? item.key : null });
}

/** "" when the name can be used, else the reason (empty, too long, or a name already taken). */
export function folderNameError(raw, folders = [], exceptId = null) {
  const name = String(raw || "").split(/\s+/).filter(Boolean).join(" ");
  if (!name) return "Give the folder a name.";
  if (name.length > FOLDER_NAME_MAX) return `Use at most ${FOLDER_NAME_MAX} characters.`;
  const taken = folders.some((f) => f.id !== exceptId && f.name.toLocaleLowerCase() === name.toLocaleLowerCase());
  return taken ? "You already have a folder with that name." : "";
}

/** "1 item", "3 items". */
export function itemCount(n) {
  const count = Number(n) || 0;
  return `${count} ${count === 1 ? "item" : "items"}`;
}

/** "120 / 2,000" for the note field. */
export function noteCount(note) {
  return `${String(note || "").length.toLocaleString("en-IN")} / ${NOTE_MAX.toLocaleString("en-IN")}`;
}

/** research_<slug>_<YYYY-MM-DD>.<fmt>, or research_<YYYY-MM-DD> when the name has no Latin letters
 * or digits (the backend's research.memo_file_name; the server's file name is the one used). */
export function memoFileName(folderName, format, date = new Date()) {
  const day = [date.getFullYear(), String(date.getMonth() + 1).padStart(2, "0"), String(date.getDate()).padStart(2, "0")].join("-");
  const slug = String(folderName || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40).replace(/-+$/g, "");
  return slug ? `research_${slug}_${day}.${format}` : `research_${day}.${format}`;
}

/** The file name from a Content-Disposition header, else the local rule. */
export function fileNameFrom(disposition, fallback) {
  const match = /filename="([^"]+)"/.exec(String(disposition || ""));
  return match ? match[1] : fallback;
}
