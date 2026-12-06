"""My research (feat/my-research): per-user folders of saved judgments, paragraphs (with their
pinpoint) and IPC <-> BNS mappings, each with an optional note, and a memo export (.docx / .txt).
No Gemini.

Storage: two tables in the users DB (auth.DB_PATH, i.e. USERS_DB when set), created with
CREATE TABLE IF NOT EXISTS at startup (main.py) and on first use. Rows hold references only
(doc_id, paragraph key, section numbers) plus the citation string; paragraph text is read from the
corpus through the reader's loaders when a folder is viewed or exported, never stored. A paragraph
item also keeps a short hash of its text and the splitter version at save time: when the text at
that key no longer matches, the item says the paragraph may have moved.

Ownership: every query is limited to the signed-in user's id; another user's folder or item is a
404. Rows reference users(id) with ON DELETE CASCADE (there is no user-delete route today).
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator

import auth
import config
import judgment_export as jx
import judgment_reader as jr
from auth import CurrentUser, get_current_user

router = APIRouter(prefix="/research", tags=["research"])

DEFAULT_FOLDER = "My research"
MAX_FOLDERS = 20  # the default folder included
MAX_ITEMS_PER_FOLDER = 200
FOLDER_NAME_MAX = 80
NOTE_MAX = 2000
EXCERPT_CHARS = 400
HASH_CHARS = 16

MOVED_NOTE = "This paragraph may have moved; check the judgment."
GONE_NOTE = "This judgment is not in the collection now."
MEMO_PUBLIC_NOTE = "Party names are left out of the headings. They appear in the judgment text."

DOC_ID = r"^[A-Za-z0-9_]{1,64}$"
BLOCK_KEY = r"^[a-z0-9-]{1,20}$"
SECTION = r"^[0-9]{1,3}[A-Za-z]{0,2}(?:\([0-9]{1,2}\))?(?:\([a-z]{1,3}\))?$"

_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS research_folders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        name TEXT NOT NULL,
        name_key TEXT NOT NULL,
        is_default INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE (user_id, name_key)
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS research_one_default ON research_folders (user_id) WHERE is_default = 1",
    """
    CREATE TABLE IF NOT EXISTS research_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        folder_id INTEGER NOT NULL REFERENCES research_folders(id) ON DELETE CASCADE,
        kind TEXT NOT NULL CHECK (kind IN ('judgment', 'paragraph', 'mapping')),
        ref_key TEXT NOT NULL,
        doc_id TEXT,
        para_key TEXT,
        ipc_section TEXT,
        bns_section TEXT,
        citation TEXT NOT NULL,
        para_hash TEXT,
        splitter_version TEXT,
        note TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE (user_id, ref_key)
    )
    """,
    "CREATE INDEX IF NOT EXISTS research_items_folder ON research_items (folder_id)",
)


# --- database ----------------------------------------------------------------------------------


def init_research_db() -> None:
    """Create the research tables if missing (idempotent; never touches existing rows)."""
    auth.init_users_db()  # users(id) must exist for the foreign keys
    with closing(sqlite3.connect(auth.DB_PATH)) as conn:
        for statement in _SCHEMA:
            conn.execute(statement)
        conn.commit()


_ready: set[str] = set()


def _conn() -> sqlite3.Connection:
    path = str(auth.DB_PATH)
    if path not in _ready:
        init_research_db()
        _ready.add(path)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _user_id(user: CurrentUser) -> int:
    if user.user_id is None:
        raise HTTPException(status_code=401, detail="Could not validate credentials")
    return int(user.user_id)


def _not_found(what: str = "folder") -> HTTPException:
    return HTTPException(status_code=404, detail=f"No such {what}.")


def default_folder_id(conn: sqlite3.Connection, user_id: int) -> int:
    """The user's default folder, created on first use."""
    now = _now()
    conn.execute(
        "INSERT OR IGNORE INTO research_folders (user_id, name, name_key, is_default, created_at, updated_at) "
        "VALUES (?, ?, ?, 1, ?, ?)", (user_id, DEFAULT_FOLDER, DEFAULT_FOLDER.casefold(), now, now))
    conn.commit()
    return conn.execute("SELECT id FROM research_folders WHERE user_id = ? AND is_default = 1", (user_id,)).fetchone()[0]


def _folder(conn: sqlite3.Connection, user_id: int, folder_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM research_folders WHERE id = ? AND user_id = ?", (folder_id, user_id)).fetchone()
    if row is None:
        raise _not_found("folder")
    return row


def _item(conn: sqlite3.Connection, user_id: int, item_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM research_items WHERE id = ? AND user_id = ?", (item_id, user_id)).fetchone()
    if row is None:
        raise _not_found("item")
    return row


def _item_count(conn: sqlite3.Connection, folder_id: int) -> int:
    return conn.execute("SELECT COUNT(*) FROM research_items WHERE folder_id = ?", (folder_id,)).fetchone()[0]


def _folder_out(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    return {"id": row["id"], "name": row["name"], "is_default": bool(row["is_default"]),
            "item_count": _item_count(conn, row["id"]), "created_at": row["created_at"],
            "updated_at": row["updated_at"]}


# --- request bodies ----------------------------------------------------------------------------


def _clean_name(value: str) -> str:
    name = " ".join(str(value).split())
    if not name:
        raise ValueError("A folder needs a name.")
    if len(name) > FOLDER_NAME_MAX:
        raise ValueError(f"A folder name can be at most {FOLDER_NAME_MAX} characters.")
    return name


class FolderBody(BaseModel):
    name: str = Field(..., max_length=400)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return _clean_name(value)


class ItemBody(BaseModel):
    kind: Literal["judgment", "paragraph", "mapping"]
    doc_id: str | None = Field(None, pattern=DOC_ID)
    key: str | None = Field(None, pattern=BLOCK_KEY)
    ipc: str | None = Field(None, max_length=12, pattern=SECTION)
    bns: str | None = Field(None, max_length=12, pattern=SECTION)
    folder_id: int | None = Field(None, ge=1)
    note: str = Field("", max_length=NOTE_MAX)


class ItemPatch(BaseModel):
    note: str | None = Field(None, max_length=NOTE_MAX)
    folder_id: int | None = Field(None, ge=1)


# --- references ----------------------------------------------------------------------------------


def text_hash(text: str) -> str:
    """A short hash of a paragraph's text, whitespace-normalised."""
    return hashlib.sha256(" ".join((text or "").split()).encode("utf-8")).hexdigest()[:HASH_CHARS]


def ref_key(kind: str, doc_id: str | None = None, key: str | None = None,
            ipc: str | None = None, bns: str | None = None) -> str:
    if kind == "judgment":
        return f"judgment:{doc_id}"
    if kind == "paragraph":
        return f"paragraph:{doc_id}#{key}"
    return f"mapping:{(ipc or '').upper()}|{(bns or '').upper()}"


def _judgment(doc_id: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """(record, reader payload) for a corpus v2 judgment, or None (unknown, or not corpus v2)."""
    if config.corpus_paths().version != "v2":
        return None
    try:
        record, split, _ = jr._parsed(str(jr._judgments_path()), doc_id)
    except KeyError:
        return None
    return record, jr.reader_payload(record, split)


def _mapping_row(ipc: str | None, bns: str | None) -> dict[str, str] | None:
    import mapping_detail

    row = mapping_detail.find_row("IPC", ipc) if ipc else mapping_detail.find_row("BNS", bns or "")
    if row is None or (ipc and bns and row["bns_section"].upper() != bns.upper()):
        return None
    return row


def resolve_new_item(body: ItemBody) -> dict[str, Any]:
    """The row fields for a new item, checked against the corpus / mapping. 404 for an unknown
    judgment or mapping, 422 for a missing field or a block that cannot be saved."""
    if body.kind in ("judgment", "paragraph"):
        if not body.doc_id:
            raise HTTPException(status_code=422, detail="doc_id is required.")
        found = _judgment(body.doc_id)
        if found is None:
            raise HTTPException(status_code=404, detail="No such judgment in the collection.")
        record, payload = found
        if body.kind == "judgment":
            return {"doc_id": body.doc_id, "citation": record.get("citation") or "",
                    "ref_key": ref_key("judgment", body.doc_id)}
        if not body.key:
            raise HTTPException(status_code=422, detail="key is required for a paragraph.")
        block = next((p for p in payload["paragraphs"] if p["key"] == body.key), None)
        if block is None:
            raise HTTPException(status_code=422, detail=f"There is no block {body.key!r} in this judgment.")
        if block["kind"] == "other_report":
            raise HTTPException(status_code=422, detail="That text belongs to another judgment in the law report.")
        return {"doc_id": body.doc_id, "para_key": body.key,
                "citation": block.get("pinpoint") or record.get("citation") or "",
                "para_hash": text_hash(block["text"]), "splitter_version": payload["splitter_version"],
                "ref_key": ref_key("paragraph", body.doc_id, body.key)}
    if not (body.ipc or body.bns):
        raise HTTPException(status_code=422, detail="ipc or bns is required for a mapping.")
    row = _mapping_row(body.ipc, body.bns)
    if row is None:
        raise HTTPException(status_code=404, detail="That mapping is not in this tool's table.")
    ipc, bns = row["ipc_section"], row["bns_section"]
    return {"ipc_section": ipc, "bns_section": bns, "citation": f"IPC {ipc} → BNS {bns}",
            "ref_key": ref_key("mapping", ipc=ipc, bns=bns)}


# --- what an item shows ----------------------------------------------------------------------------


def mapping_cautions(ipc: str, bns: str) -> tuple[list[str], list[str]]:
    """(status notes, collision warnings) for a mapping, from the section checker's sources."""
    import section_check
    import section_texts

    notes: list[str] = []
    for code, section in (("IPC", ipc), ("BNS", bns)):
        note = section_check.status_note(code, section.upper())
        if note and note not in notes:
            notes.append(note)
    warnings: list[str] = []
    seen: set[str] = set()
    for section in (ipc, bns):
        collision = section_texts.collision_for(section.upper())
        if collision and collision["number"] not in seen:
            seen.add(collision["number"])
            n = collision["number"]
            warnings.append(f"Number {n} means different things: IPC {n} is {collision['IPC']['title']}; "
                            f"BNS {n} is {collision['BNS']['title']}.")
    return notes, warnings


def item_view(row: sqlite3.Row, full_text: bool = False) -> dict[str, Any]:
    """An item as the page (or the memo, with ``full_text``) shows it."""
    out: dict[str, Any] = {
        "id": row["id"], "folder_id": row["folder_id"], "kind": row["kind"], "ref_key": row["ref_key"],
        "doc_id": row["doc_id"], "key": row["para_key"], "citation": row["citation"], "note": row["note"],
        "created_at": row["created_at"], "updated_at": row["updated_at"],
        "title": None, "year": None, "label": None, "excerpt": None, "available": True, "moved": False,
        "ipc": row["ipc_section"], "bns": row["bns_section"], "mapping_title": None,
        "status_notes": [], "collisions": [],
    }
    if full_text:
        out["text"] = None
    if row["kind"] == "mapping":
        found = _mapping_row(row["ipc_section"], row["bns_section"])
        out["available"] = found is not None
        out["mapping_title"] = found["section_title"] if found else None
        out["status_notes"], out["collisions"] = mapping_cautions(row["ipc_section"], row["bns_section"])
        return out
    from decision_year import decision_year

    found = _judgment(row["doc_id"])
    if found is None:
        out["available"] = False
        return out
    record, payload = found
    out["title"] = record.get("title") or ""
    out["year"] = decision_year(record)
    if row["kind"] == "paragraph":
        block = next((p for p in payload["paragraphs"] if p["key"] == row["para_key"]), None)
        if block is None or text_hash(block["text"]) != row["para_hash"]:
            out["moved"] = True
        else:
            out["label"] = jx.block_label(block, payload.get("opinions") or 1)
            out["excerpt"] = block["text"][:EXCERPT_CHARS] + ("…" if len(block["text"]) > EXCERPT_CHARS else "")
            if full_text:
                out["text"] = block["text"]
    return out


# --- memo ----------------------------------------------------------------------------------------


def memo_file_name(folder_name: str, fmt: str, today: datetime | None = None) -> str:
    """research_<folder slug>_<YYYY-MM-DD>.<fmt>; research_<YYYY-MM-DD> when the slug is empty
    (a name with no Latin letters or digits, e.g. in Tamil)."""
    date = (today or datetime.now()).strftime("%Y-%m-%d")
    slug = re.sub(r"[^a-z0-9]+", "-", folder_name.lower()).strip("-")[:40].strip("-")
    return f"research_{slug}_{date}.{fmt}" if slug else f"research_{date}.{fmt}"


def memo_lines(folder_name: str, items: list[dict[str, Any]], role: str,
               today: datetime | None = None) -> list[jx.Line]:
    """Folder name, date, then each item: title (public wording for public), citation with
    pinpoint, the paragraph text or the mapping with its cautions, the user's note; the source line."""
    date = (today or datetime.now()).strftime("%d %B %Y").lstrip("0")
    lines = [jx.Line("title", f"Research memo: {folder_name}"), jx.Line("meta", f"Prepared on {date}"),
             jx.Line("meta", f"Items: {len(items)}")]
    if role == "public" and any(i["kind"] != "mapping" for i in items):
        lines.append(jx.Line("note", MEMO_PUBLIC_NOTE))
    for n, item in enumerate(items, start=1):
        if item["kind"] == "mapping":
            title = f"IPC {item['ipc']} → BNS {item['bns']}"
            if item["mapping_title"]:
                title += f": {item['mapping_title']}"
            lines.append(jx.Line("heading", f"{n}. {title}"))
            lines.append(jx.Line("cite", f"Mapping: {item['citation']}"))
            lines += [jx.Line("note", f"Status: {s}") for s in item["status_notes"]]
            lines += [jx.Line("note", f"Caution: {c}") for c in item["collisions"]]
        else:
            title = (jx.export_title({"title": item["title"], "year": item["year"]}, role)
                     if item["available"] else "A Supreme Court judgment")
            lines.append(jx.Line("heading", f"{n}. {title}"))
            lines.append(jx.Line("cite", f"Cite as: {item['citation']}"))
            if not item["available"]:
                lines.append(jx.Line("note", GONE_NOTE))
            elif item["kind"] == "paragraph":
                if item["moved"]:
                    lines.append(jx.Line("note", MOVED_NOTE))
                else:
                    lines.append(jx.Line("label", item["label"]))
                    lines.append(jx.Line("text", item["text"]))
        if item["note"]:
            lines.append(jx.Line("text", f"Your note: {item['note']}"))
    lines.append(jx.Line("foot", jr.ATTRIBUTION))
    if any(i["kind"] == "paragraph" for i in items):
        lines.append(jx.Line("foot", f"Paragraphs as LexBridge reads them ({jr.SPLITTER_VERSION})."))
    return [jx.Line(line.kind, jx._clean(line.text)) for line in lines]


# --- routes ----------------------------------------------------------------------------------------


@router.get("/folders")
def list_folders(user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:
    uid = _user_id(user)
    with closing(_conn()) as conn:
        default_folder_id(conn, uid)
        rows = conn.execute("SELECT * FROM research_folders WHERE user_id = ? ORDER BY is_default DESC, id",
                            (uid,)).fetchall()
        return {"folders": [_folder_out(conn, r) for r in rows],
                "limits": {"folders": MAX_FOLDERS, "items_per_folder": MAX_ITEMS_PER_FOLDER,
                           "folder_name": FOLDER_NAME_MAX, "note": NOTE_MAX}}


@router.post("/folders", status_code=201)
def create_folder(body: FolderBody, user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:
    uid = _user_id(user)
    with closing(_conn()) as conn:
        default_folder_id(conn, uid)
        count = conn.execute("SELECT COUNT(*) FROM research_folders WHERE user_id = ?", (uid,)).fetchone()[0]
        if count >= MAX_FOLDERS:
            raise HTTPException(status_code=422, detail=f"You can have at most {MAX_FOLDERS} folders.")
        now = _now()
        try:
            cursor = conn.execute(
                "INSERT INTO research_folders (user_id, name, name_key, is_default, created_at, updated_at) "
                "VALUES (?, ?, ?, 0, ?, ?)", (uid, body.name, body.name.casefold(), now, now))
            conn.commit()
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="You already have a folder with that name.") from None
        return _folder_out(conn, _folder(conn, uid, cursor.lastrowid))


@router.patch("/folders/{folder_id}")
def rename_folder(folder_id: int, body: FolderBody, user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:
    uid = _user_id(user)
    with closing(_conn()) as conn:
        row = _folder(conn, uid, folder_id)
        if row["is_default"]:
            raise HTTPException(status_code=422, detail="The default folder cannot be renamed.")
        try:
            conn.execute("UPDATE research_folders SET name = ?, name_key = ?, updated_at = ? WHERE id = ?",
                         (body.name, body.name.casefold(), _now(), folder_id))
            conn.commit()
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="You already have a folder with that name.") from None
        return _folder_out(conn, _folder(conn, uid, folder_id))


@router.delete("/folders/{folder_id}", status_code=204)
def delete_folder(folder_id: int, user: CurrentUser = Depends(get_current_user)) -> Response:
    uid = _user_id(user)
    with closing(_conn()) as conn:
        row = _folder(conn, uid, folder_id)
        if row["is_default"]:
            raise HTTPException(status_code=422, detail="The default folder cannot be deleted.")
        conn.execute("DELETE FROM research_folders WHERE id = ? AND user_id = ?", (folder_id, uid))  # items cascade
        conn.commit()
    return Response(status_code=204)


def _folder_items(conn: sqlite3.Connection, folder_id: int) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM research_items WHERE folder_id = ? ORDER BY id", (folder_id,)).fetchall()


@router.get("/folders/{folder_id}")
def get_folder(folder_id: int, user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:
    uid = _user_id(user)
    with closing(_conn()) as conn:
        folder = _folder(conn, uid, folder_id)
        return {"folder": _folder_out(conn, folder), "items": [item_view(r) for r in _folder_items(conn, folder_id)]}


@router.get("/folders/{folder_id}/export")
def export_folder(folder_id: int, format: Literal["docx", "txt"] = Query("docx"),  # noqa: A002
                  user: CurrentUser = Depends(get_current_user)) -> Response:
    uid = _user_id(user)
    with closing(_conn()) as conn:
        folder = _folder(conn, uid, folder_id)
        items = [item_view(r, full_text=True) for r in _folder_items(conn, folder_id)]
    lines = memo_lines(folder["name"], items, user.role)
    body = jx.render_docx(lines, lines[0].text) if format == "docx" else jx.render_txt(lines)
    name = memo_file_name(folder["name"], format)
    return Response(content=body, media_type=jx.MEDIA_TYPES[format], headers={
        "Content-Disposition": f'attachment; filename="{name}"',
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    })


@router.get("/saved")
def saved_refs(user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:
    uid = _user_id(user)
    with closing(_conn()) as conn:
        rows = conn.execute("SELECT id, folder_id, ref_key FROM research_items WHERE user_id = ?", (uid,)).fetchall()
    return {"refs": {r["ref_key"]: {"item_id": r["id"], "folder_id": r["folder_id"]} for r in rows}}


@router.post("/items", status_code=201)
def add_item(body: ItemBody, response: Response, user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:
    uid = _user_id(user)
    fields = resolve_new_item(body)
    with closing(_conn()) as conn:
        existing = conn.execute("SELECT * FROM research_items WHERE user_id = ? AND ref_key = ?",
                                (uid, fields["ref_key"])).fetchone()
        if existing is not None:
            response.status_code = 200  # already saved: nothing changes
            return {"created": False, "item": item_view(existing)}
        folder_id = body.folder_id if body.folder_id is not None else default_folder_id(conn, uid)
        _folder(conn, uid, folder_id)
        if _item_count(conn, folder_id) >= MAX_ITEMS_PER_FOLDER:
            raise HTTPException(status_code=422, detail=f"A folder can hold at most {MAX_ITEMS_PER_FOLDER} items.")
        now = _now()
        columns = ["user_id", "folder_id", "kind", "note", "created_at", "updated_at", *fields]
        values = [uid, folder_id, body.kind, body.note, now, now, *fields.values()]
        try:
            cursor = conn.execute(f"INSERT INTO research_items ({', '.join(columns)}) "
                                  f"VALUES ({', '.join('?' * len(columns))})", values)
            conn.commit()
        except sqlite3.IntegrityError:  # saved at the same moment by another request
            row = conn.execute("SELECT * FROM research_items WHERE user_id = ? AND ref_key = ?",
                               (uid, fields["ref_key"])).fetchone()
            response.status_code = 200
            return {"created": False, "item": item_view(row)}
        return {"created": True, "item": item_view(_item(conn, uid, cursor.lastrowid))}


@router.patch("/items/{item_id}")
def update_item(item_id: int, body: ItemPatch, user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:
    uid = _user_id(user)
    with closing(_conn()) as conn:
        row = _item(conn, uid, item_id)
        folder_id, note = row["folder_id"], row["note"]
        if body.folder_id is not None and body.folder_id != folder_id:
            _folder(conn, uid, body.folder_id)
            if _item_count(conn, body.folder_id) >= MAX_ITEMS_PER_FOLDER:
                raise HTTPException(status_code=422, detail=f"A folder can hold at most {MAX_ITEMS_PER_FOLDER} items.")
            folder_id = body.folder_id
        if body.note is not None:
            note = body.note
        conn.execute("UPDATE research_items SET folder_id = ?, note = ?, updated_at = ? WHERE id = ? AND user_id = ?",
                     (folder_id, note, _now(), item_id, uid))
        conn.commit()
        return {"item": item_view(_item(conn, uid, item_id))}


@router.delete("/items/{item_id}", status_code=204)
def remove_item(item_id: int, user: CurrentUser = Depends(get_current_user)) -> Response:
    uid = _user_id(user)
    with closing(_conn()) as conn:
        _item(conn, uid, item_id)
        conn.execute("DELETE FROM research_items WHERE id = ? AND user_id = ?", (item_id, uid))
        conn.commit()
    return Response(status_code=204)
