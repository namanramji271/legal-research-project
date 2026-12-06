import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { API_BASE, authFetch } from "../api.js";
import { apiFetch, errorState, readJson } from "../apiErrors.js";
import Icon from "../components/Icon.jsx";
import PageHeader from "../components/PageHeader.jsx";
import { refreshSaved } from "../components/savedStore.js";
import { MappingBadge } from "../components/SectionChip.jsx";
import { ErrorNotice } from "../components/ServiceStatus.jsx";
import StatusLine from "../components/StatusLine.jsx";
import {
  EMPTY_FOLDER_TEXT, EMPTY_TEXT, FOLDERS_MAX, FOLDER_NAME_MAX, GONE_NOTE, KIND_LABELS, MOVED_NOTE, NOTE_MAX, RESEARCH_PATHS,
  fileNameFrom, folderNameError, itemCount, itemHref, itemTitle, memoFileName, noteCount,
} from "../utils/research.js";
import "./myResearch.css";

async function request(path, options = {}, fallback = "The request failed") {
  const init = { ...options };
  if (options.json !== undefined) {
    init.method = options.method || "POST";
    init.headers = { "Content-Type": "application/json" };
    init.body = JSON.stringify(options.json);
    delete init.json;
  }
  // 4xx/5xx: the server's message; "offline" only when no answer came (apiErrors.apiFetch).
  return apiFetch(authFetch, `${API_BASE}${path}`, init, fallback);
}

function saveBlob(blob, name) {
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => window.URL.revokeObjectURL(url), 1000);
}

function ItemRow({ item, role, folders, onOpenSection, onChanged, onRemoved, focus }) {
  const [draft, setDraft] = useState(item.note || "");
  const [busy, setBusy] = useState(null); // "note" | "move" | "remove"
  const [message, setMessage] = useState("");
  const [error, setError] = useState(null);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const rowRef = useRef(null);
  const title = itemTitle(item, role);
  const href = itemHref(item);
  const noteId = `ri-note-${item.id}`;

  useEffect(() => setDraft(item.note || ""), [item.note]);
  useEffect(() => {
    if (focus && rowRef.current) {
      rowRef.current.scrollIntoView({ block: "center" });
      rowRef.current.focus({ preventScroll: true });
    }
  }, [focus]);

  async function patch(body, what) {
    setBusy(what);
    setError(null);
    setMessage("");
    try {
      const response = await request(RESEARCH_PATHS.item(item.id), { method: "PATCH", json: body }, "Saving the change failed");
      const data = await readJson(response);
      onChanged(data.item, what);
      setMessage(what === "note" ? "Note saved." : "Moved.");
    } catch (e) {
      setError(errorState(e));
    } finally {
      setBusy(null);
    }
  }

  async function remove() {
    setBusy("remove");
    setError(null);
    try {
      await request(RESEARCH_PATHS.item(item.id), { method: "DELETE" }, "Removing the item failed");
      onRemoved(item);
    } catch (e) {
      setError(errorState(e));
      setBusy(null);
    }
  }

  const kindWord = item.kind === "paragraph" && item.label ? `${KIND_LABELS.paragraph} · ${item.label}` : KIND_LABELS[item.kind];
  const others = folders.filter((f) => f.id !== item.folder_id);
  return (
    <li className={`ri-item${focus ? " is-focus" : ""}`} ref={rowRef} tabIndex={-1} aria-labelledby={`ri-title-${item.id}`}>
      <p className="ri-kind">{kindWord}</p>
      <h3 className="ri-title" id={`ri-title-${item.id}`}>
        {href ? (
          <a href={href}>{title}</a>
        ) : item.kind === "mapping" ? (
          <button type="button" className="ri-title-button" onClick={() => onOpenSection({ code: "IPC", section: item.ipc })}>
            {title}
          </button>
        ) : (
          title
        )}
      </h3>
      {item.kind === "mapping" ? (
        <div className="ri-mapping">
          <MappingBadge ipc={item.ipc} bns={item.bns} />
        </div>
      ) : (
        <p className="ri-cite">{item.citation}</p>
      )}
      {item.kind === "mapping" &&
        item.status_notes.map((text) => (
          <StatusLine key={text} level="notice" word="Status." className="ri-status">
            {text}
          </StatusLine>
        ))}
      {item.kind === "mapping" &&
        item.collisions.map((text) => (
          <StatusLine key={text} level="caution" word="Same number, different offence." className="ri-status">
            {text}
          </StatusLine>
        ))}
      {!item.available && item.kind !== "mapping" && (
        <StatusLine level="caution" className="ri-status">{GONE_NOTE}</StatusLine>
      )}
      {item.kind === "paragraph" && item.available && item.moved && (
        <StatusLine level="caution" className="ri-status">{MOVED_NOTE}</StatusLine>
      )}
      {item.excerpt && <blockquote className="ri-excerpt">{item.excerpt}</blockquote>}

      <form
        className="ri-note"
        onSubmit={(event) => {
          event.preventDefault();
          patch({ note: draft }, "note");
        }}
      >
        <label htmlFor={noteId} className="ri-label">Your note</label>
        <textarea
          id={noteId}
          value={draft}
          maxLength={NOTE_MAX}
          rows={draft ? 3 : 2}
          onChange={(event) => setDraft(event.target.value)}
          aria-describedby={`${noteId}-count`}
        />
        <div className="ri-note-row">
          <span id={`${noteId}-count`} className="ri-count">{noteCount(draft)}</span>
          <button type="submit" className="result-action" disabled={busy !== null || draft === (item.note || "")}>
            {busy === "note" ? "Saving…" : "Save note"}
          </button>
        </div>
      </form>

      <div className="ri-actions">
        {others.length > 0 && (
          <label className="ri-move">
            <span>Move to</span>
            <select
              value=""
              disabled={busy !== null}
              onChange={(event) => event.target.value && patch({ folder_id: Number(event.target.value) }, "move")}
            >
              <option value="">Choose a folder…</option>
              {others.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {confirmRemove ? (
          <span className="ri-confirm" role="group" aria-label="Confirm remove">
            <span>Remove this item{item.note ? " and its note" : ""}?</span>
            <button type="button" className="result-action ri-danger" onClick={remove} disabled={busy !== null}>
              {busy === "remove" ? "Removing…" : "Remove"}
            </button>
            <button type="button" className="result-action" onClick={() => setConfirmRemove(false)}>
              Cancel
            </button>
          </span>
        ) : (
          <button type="button" className="result-action" onClick={() => setConfirmRemove(true)}>
            <Icon name="close" />
            <span>Remove</span>
          </button>
        )}
      </div>
      <p className="visually-hidden" role="status" aria-live="polite">{message}</p>
      {error && <ErrorNotice error={error} what="The change" />}
    </li>
  );
}

/**
 * My research (feat/my-research): the user's folders on the left, the chosen folder's saved
 * judgments, paragraphs and mappings on the right, each with a note, Move to and Remove; folder
 * create / rename / delete (with an inline confirmation) and the memo download (.docx / .txt).
 */
export default function MyResearchPage({ role, focus = null, onOpenSection }) {
  const [folders, setFolders] = useState({ status: "loading", list: [], error: null });
  const [selected, setSelected] = useState(focus?.folderId ?? null);
  const [folder, setFolder] = useState({ status: "idle", data: null, error: null });
  const [attempt, setAttempt] = useState(0);
  const [newName, setNewName] = useState("");
  const [newError, setNewError] = useState("");
  const [renaming, setRenaming] = useState(null); // draft name, or null
  const [renameError, setRenameError] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [folderError, setFolderError] = useState(null);
  const [downloading, setDownloading] = useState(null);
  const [focusItem, setFocusItem] = useState(focus?.itemId ?? null);

  useEffect(() => {
    if (focus) {
      setSelected(focus.folderId);
      setFocusItem(focus.itemId);
    }
  }, [focus]);

  const loadFolders = useCallback(async () => {
    try {
      const data = await readJson(await request(RESEARCH_PATHS.folders, {}, "Loading your folders failed"));
      setFolders({ status: "ready", list: data.folders, error: null });
      setSelected((current) => (data.folders.some((f) => f.id === current) ? current : data.folders[0]?.id ?? null));
    } catch (e) {
      setFolders((prev) => ({ ...prev, status: "error", error: errorState(e) }));
    }
  }, []);

  useEffect(() => {
    loadFolders();
  }, [loadFolders, attempt]);

  useEffect(() => {
    if (selected == null) return undefined;
    let cancelled = false;
    setFolder((prev) => ({ status: "loading", data: prev.data?.folder.id === selected ? prev.data : null, error: null }));
    setRenaming(null);
    setConfirmDelete(false);
    setFolderError(null);
    request(RESEARCH_PATHS.folder(selected), {}, "Opening the folder failed")
      .then(readJson)
      .then((data) => !cancelled && setFolder({ status: "ready", data, error: null }))
      .catch((e) => !cancelled && setFolder({ status: "error", data: null, error: errorState(e) }));
    return () => {
      cancelled = true;
    };
  }, [selected, attempt]);

  const list = folders.list;
  const current = list.find((f) => f.id === selected) || null;
  const total = useMemo(() => list.reduce((n, f) => n + f.item_count, 0), [list]);

  function afterChange() {
    loadFolders();
    refreshSaved();
  }

  async function createFolder(event) {
    event.preventDefault();
    const problem = folderNameError(newName, list);
    if (problem) {
      setNewError(problem);
      return;
    }
    try {
      const created = await readJson(await request(RESEARCH_PATHS.folders, { json: { name: newName } }, "Creating the folder failed"));
      setNewName("");
      setNewError("");
      await loadFolders();
      setSelected(created.id);
    } catch (e) {
      setNewError(e.message || "Creating the folder failed.");
    }
  }

  async function renameFolder(event) {
    event.preventDefault();
    const problem = folderNameError(renaming, list, current.id);
    if (problem) {
      setRenameError(problem);
      return;
    }
    try {
      await request(RESEARCH_PATHS.folder(current.id), { method: "PATCH", json: { name: renaming } }, "Renaming failed");
      setRenaming(null);
      setRenameError("");
      await loadFolders();
      setAttempt((n) => n + 1);
    } catch (e) {
      setRenameError(e.message || "Renaming failed.");
    }
  }

  async function deleteFolder() {
    try {
      await request(RESEARCH_PATHS.folder(current.id), { method: "DELETE" }, "Deleting the folder failed");
      setConfirmDelete(false);
      setSelected(list.find((f) => f.is_default)?.id ?? null);
      afterChange();
    } catch (e) {
      setFolderError(errorState(e));
    }
  }

  async function download(format) {
    setDownloading(format);
    setFolderError(null);
    try {
      const response = await request(RESEARCH_PATHS.exportFolder(current.id, format), {}, "The download failed");
      saveBlob(await response.blob(), fileNameFrom(response.headers.get("Content-Disposition"), memoFileName(current.name, format)));
    } catch (e) {
      setFolderError(errorState(e));
    } finally {
      setDownloading(null);
    }
  }

  function itemChanged(item, what) {
    if (what === "move") {
      setFolder((prev) => ({ ...prev, data: { ...prev.data, items: prev.data.items.filter((i) => i.id !== item.id) } }));
      afterChange();
    } else {
      setFolder((prev) => ({ ...prev, data: { ...prev.data, items: prev.data.items.map((i) => (i.id === item.id ? item : i)) } }));
    }
  }

  function itemRemoved(item) {
    setFolder((prev) => ({ ...prev, data: { ...prev.data, items: prev.data.items.filter((i) => i.id !== item.id) } }));
    afterChange();
  }

  const header = <PageHeader title="My research" purpose="Judgments, paragraphs and mappings you saved, with your notes." />;

  if (folders.status === "loading") {
    return (
      <div className="ri-page">
        {header}
        <p className="ri-loading" role="status">Opening your research…</p>
      </div>
    );
  }
  if (folders.status === "error" && !list.length) {
    return (
      <div className="ri-page">
        {header}
        <ErrorNotice error={folders.error} what="My research" plain={role === "public"} onRetry={() => setAttempt((n) => n + 1)} />
      </div>
    );
  }

  const items = folder.data?.folder.id === selected ? folder.data.items : [];
  return (
    <div className="ri-page">
      {header}
      {total === 0 && <StatusLine level="info" className="ri-empty-all">{EMPTY_TEXT}</StatusLine>}
      <div className="ri-layout">
        <nav className="ri-folders" aria-label="Folders">
          <h2 className="ri-h">Folders</h2>
          <ul>
            {list.map((f) => (
              <li key={f.id}>
                <button
                  type="button"
                  className="ri-folder"
                  aria-current={f.id === selected ? "true" : undefined}
                  onClick={() => setSelected(f.id)}
                >
                  <Icon name="folder" />
                  <span className="ri-folder-name">{f.name}</span>
                  <span className="ri-folder-count" aria-label={itemCount(f.item_count)}>
                    {f.item_count}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {list.length < FOLDERS_MAX ? (
            <form className="ri-new" onSubmit={createFolder} noValidate>
              <label htmlFor="ri-new-name" className="ri-label">New folder</label>
              <div className="ri-new-row">
                <input
                  id="ri-new-name"
                  value={newName}
                  maxLength={FOLDER_NAME_MAX + 20}
                  onChange={(event) => {
                    setNewName(event.target.value);
                    setNewError("");
                  }}
                  aria-invalid={Boolean(newError)}
                  aria-describedby={newError ? "ri-new-error" : undefined}
                  placeholder="e.g. Private defence"
                />
                <button type="submit" className="result-action">Create</button>
              </div>
              {newError && <p id="ri-new-error" className="ri-field-error" role="alert">{newError}</p>}
            </form>
          ) : (
            <p className="ri-hint">You have {FOLDERS_MAX} folders, the most allowed.</p>
          )}
        </nav>

        <section className="ri-main" aria-label={current ? `Folder: ${current.name}` : "Folder"}>
          {current && (
            <div className="ri-folder-head">
              {renaming !== null ? (
                <form className="ri-rename" onSubmit={renameFolder} noValidate>
                  <label htmlFor="ri-rename" className="visually-hidden">Folder name</label>
                  <input
                    id="ri-rename"
                    value={renaming}
                    autoFocus
                    onChange={(event) => {
                      setRenaming(event.target.value);
                      setRenameError("");
                    }}
                    onKeyDown={(event) => event.key === "Escape" && setRenaming(null)}
                    aria-invalid={Boolean(renameError)}
                  />
                  <button type="submit" className="result-action">Save name</button>
                  <button type="button" className="result-action" onClick={() => setRenaming(null)}>Cancel</button>
                  {renameError && <p className="ri-field-error" role="alert">{renameError}</p>}
                </form>
              ) : (
                <h2 className="ri-folder-title">
                  {current.name} <span className="ri-folder-meta">{itemCount(current.item_count)}</span>
                </h2>
              )}
              <div className="ri-folder-actions">
                <button type="button" className="result-action" disabled={!current.item_count || downloading !== null} onClick={() => download("docx")}>
                  <Icon name="download" />
                  <span>{downloading === "docx" ? "Preparing…" : "Memo (.docx)"}</span>
                </button>
                <button type="button" className="result-action" disabled={!current.item_count || downloading !== null} onClick={() => download("txt")}>
                  <Icon name="download" />
                  <span>{downloading === "txt" ? "Preparing…" : "Memo (.txt)"}</span>
                </button>
                {!current.is_default && renaming === null && (
                  <>
                    <button type="button" className="result-action" onClick={() => setRenaming(current.name)}>Rename</button>
                    <button type="button" className="result-action" onClick={() => setConfirmDelete(true)}>Delete folder</button>
                  </>
                )}
              </div>
              {confirmDelete && (
                <StatusLine
                  level="caution"
                  as="div"
                  className="ri-confirm-delete"
                  word={`Delete “${current.name}”?`}
                  action={
                    <span className="ri-confirm-buttons">
                      <button type="button" className="result-action ri-danger" onClick={deleteFolder}>
                        Delete folder{current.item_count ? ` and ${itemCount(current.item_count)}` : ""}
                      </button>
                      <button type="button" className="result-action" onClick={() => setConfirmDelete(false)}>Cancel</button>
                    </span>
                  }
                >
                  {current.item_count
                    ? `Its ${itemCount(current.item_count)} and their notes will be deleted too. This cannot be undone.`
                    : "This cannot be undone."}
                </StatusLine>
              )}
              {folderError && <ErrorNotice error={folderError} what="That" />}
            </div>
          )}

          {folder.status === "error" ? (
            <ErrorNotice error={folder.error} what="The folder" onRetry={() => setAttempt((n) => n + 1)} />
          ) : folder.status === "loading" && !items.length ? (
            <p className="ri-loading" role="status">Opening the folder…</p>
          ) : items.length === 0 ? (
            total > 0 && <p className="ri-empty">{EMPTY_FOLDER_TEXT}</p>
          ) : (
            <ul className="ri-items">
              {items.map((item) => (
                <ItemRow
                  key={item.id}
                  item={item}
                  role={role}
                  folders={list}
                  focus={item.id === focusItem}
                  onOpenSection={onOpenSection}
                  onChanged={itemChanged}
                  onRemoved={itemRemoved}
                />
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
