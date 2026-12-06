"""My research (feat/my-research): the store (folders, items, limits, duplicates, cascade),
ownership (401, another user's folder or item is 404) and the memo export (.docx / .txt, public
wording, pinpoints, mapping cautions, moved paragraphs, file names). A tiny corpus v2 in tmp_path
stands in for backend/data; a temporary users DB; every Gemini entry point raises."""

from __future__ import annotations

import dataclasses
import io
import json
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-for-research")
os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")

import auth  # noqa: E402
import config  # noqa: E402
import documents  # noqa: E402
import gemini  # noqa: E402
import judgment_reader as jr  # noqa: E402
import qa  # noqa: E402
import research  # noqa: E402

app = FastAPI()
app.include_router(auth.router)
app.include_router(research.router)

BODY = "The learned counsel for the appellant was heard at length on the\nfacts of the case and the evidence on record before us.\n"
TEXT = "JUDGMENT\n" + "".join(f"{n}. Paragraph {n} on the right of private defence.\n{BODY}" for n in range(1, 6))
JUDGMENTS = [("1983_2_690_698", "ANIL versus STATE OF BIHAR", "[1983] 2 S.C.R. 690", "12-04-1983", TEXT)]


def _record(doc_id, title, citation, date, text):
    return {"doc_id": doc_id, "case_name": f"{title} {citation}", "citation": citation, "title": title,
            "year": int(doc_id[:4]), "decision_date": date, "court": "Supreme Court of India",
            "headnote": "Headnote.", "full_text": text, "ipc_sections": ["302"], "bns_sections": [],
            "groups": [], "type": "in_scope", "tier": 1}


def _clear():
    for cached in (documents._load_judgments_index_for, jr._parsed, jr._chunk_texts, jr._other_report_from):
        cached.cache_clear()
    jr._in_other_report.clear()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    (tmp_path / "judgments.jsonl").write_text("\n".join(json.dumps(_record(*j)) for j in JUDGMENTS), encoding="utf-8")
    (tmp_path / "chunks.jsonl").write_text("", encoding="utf-8")
    paths = dataclasses.replace(config.corpus_paths("v2", "exclude"), judgments=tmp_path / "judgments.jsonl",
                                chunks=tmp_path / "chunks.jsonl")
    monkeypatch.setattr(config, "corpus_paths", lambda *a, **k: paths)
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "users_test.db")
    _clear()
    research.init_research_db()
    yield TestClient(app)
    _clear()


@pytest.fixture(autouse=True)
def no_gemini(monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("Gemini must not be called by My research")

    for module, name in ((gemini, "generate_text"), (gemini, "cached_generate"), (gemini, "request"),
                         (qa, "_gemini_generate"), (qa, "_call_gemini_with_retry"), (documents, "summarize_case")):
        monkeypatch.setattr(module, name, boom)


def _headers(client, name="anil_lawyer", role="lawyer"):
    password = "a-long-passphrase-1"
    client.post("/auth/signup", json={"username": name, "password": password, "role": role})
    token = client.post("/auth/login", json={"username": name, "password": password}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _default(client, h):
    return client.get("/research/folders", headers=h).json()["folders"][0]


def _add(client, h, **body):
    return client.post("/research/items", json=body, headers=h)


# --- store -------------------------------------------------------------------------------------


def test_tables_are_created_idempotently(client):
    research.init_research_db()
    research.init_research_db()
    with sqlite3.connect(auth.DB_PATH) as conn:
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"users", "research_folders", "research_items"} <= names


def test_default_folder_and_folder_crud(client):
    h = _headers(client)
    folders = client.get("/research/folders", headers=h).json()
    assert [(f["name"], f["is_default"], f["item_count"]) for f in folders["folders"]] == [("My research", True, 0)]
    assert folders["limits"] == {"folders": 20, "items_per_folder": 200, "folder_name": 80, "note": 2000}
    created = client.post("/research/folders", json={"name": "  Private   defence  "}, headers=h)
    assert created.status_code == 201 and created.json()["name"] == "Private defence"
    fid = created.json()["id"]
    assert client.post("/research/folders", json={"name": "private DEFENCE"}, headers=h).status_code == 409
    renamed = client.patch(f"/research/folders/{fid}", json={"name": "Exceptions to 300"}, headers=h)
    assert renamed.status_code == 200 and renamed.json()["name"] == "Exceptions to 300"
    default_id = _default(client, h)["id"]
    assert client.patch(f"/research/folders/{default_id}", json={"name": "x"}, headers=h).status_code == 422
    assert client.delete(f"/research/folders/{default_id}", headers=h).status_code == 422
    assert client.delete(f"/research/folders/{fid}", headers=h).status_code == 204
    assert [f["name"] for f in client.get("/research/folders", headers=h).json()["folders"]] == ["My research"]


def test_folder_limits(client):
    h = _headers(client)
    assert client.post("/research/folders", json={"name": "x" * 81}, headers=h).status_code == 422
    assert client.post("/research/folders", json={"name": "   "}, headers=h).status_code == 422
    assert client.post("/research/folders", json={"name": "x" * 80}, headers=h).status_code == 201
    for n in range(18):
        assert client.post("/research/folders", json={"name": f"Folder {n}"}, headers=h).status_code == 201
    response = client.post("/research/folders", json={"name": "One too many"}, headers=h)
    assert response.status_code == 422 and "20 folders" in response.json()["detail"]


def test_add_each_kind_and_duplicates(client):
    h = _headers(client)
    judgment = _add(client, h, kind="judgment", doc_id="1983_2_690_698", note="Leading case.")
    assert judgment.status_code == 201 and judgment.json()["created"] is True
    item = judgment.json()["item"]
    assert (item["citation"], item["title"], item["year"], item["note"]) == (
        "[1983] 2 S.C.R. 690", "ANIL versus STATE OF BIHAR", 1983, "Leading case.")
    para = _add(client, h, kind="paragraph", doc_id="1983_2_690_698", key="para-3").json()["item"]
    assert (para["citation"], para["label"], para["moved"]) == ("[1983] 2 S.C.R. 690, para 3", "para 3", False)
    assert para["excerpt"].startswith("3. Paragraph 3 on the right of private defence.")
    mapping = _add(client, h, kind="mapping", ipc="302", bns="103(1)").json()["item"]
    assert (mapping["citation"], mapping["ipc"], mapping["bns"]) == ("IPC 302 → BNS 103(1)", "302", "103(1)")
    assert mapping["mapping_title"]
    again = _add(client, h, kind="paragraph", doc_id="1983_2_690_698", key="para-3", note="ignored")
    assert again.status_code == 200 and again.json()["created"] is False and again.json()["item"]["id"] == para["id"]
    assert again.json()["item"]["note"] == ""
    refs = client.get("/research/saved", headers=h).json()["refs"]
    assert set(refs) == {"judgment:1983_2_690_698", "paragraph:1983_2_690_698#para-3", "mapping:302|103(1)"}


def test_add_checks(client):
    h = _headers(client)
    assert _add(client, h, kind="judgment", doc_id="1999_1_1_9").status_code == 404
    assert _add(client, h, kind="judgment").status_code == 422
    assert _add(client, h, kind="paragraph", doc_id="1983_2_690_698").status_code == 422
    assert _add(client, h, kind="paragraph", doc_id="1983_2_690_698", key="para-99").status_code == 422
    assert _add(client, h, kind="mapping", ipc="999").status_code == 404
    assert _add(client, h, kind="mapping", ipc="302", bns="104").status_code == 404
    assert _add(client, h, kind="mapping").status_code == 422
    assert _add(client, h, kind="judgment", doc_id="../etc").status_code == 422
    assert _add(client, h, kind="judgment", doc_id="1983_2_690_698", note="n" * 2001).status_code == 422
    assert _add(client, h, kind="judgment", doc_id="1983_2_690_698", note="n" * 2000).status_code == 201


def test_note_move_remove_and_item_limit(client, monkeypatch):
    h = _headers(client)
    item = _add(client, h, kind="judgment", doc_id="1983_2_690_698").json()["item"]
    other = client.post("/research/folders", json={"name": "Other"}, headers=h).json()
    patched = client.patch(f"/research/items/{item['id']}", json={"note": "Read para 3.", "folder_id": other["id"]}, headers=h)
    assert patched.status_code == 200 and (patched.json()["item"]["note"], patched.json()["item"]["folder_id"]) == (
        "Read para 3.", other["id"])
    assert client.patch(f"/research/items/{item['id']}", json={"note": "x" * 2001}, headers=h).status_code == 422
    assert client.get(f"/research/folders/{other['id']}", headers=h).json()["folder"]["item_count"] == 1
    monkeypatch.setattr(research, "MAX_ITEMS_PER_FOLDER", 1)
    second = _add(client, h, kind="paragraph", doc_id="1983_2_690_698", key="para-1").json()["item"]
    full = client.patch(f"/research/items/{second['id']}", json={"folder_id": other["id"]}, headers=h)
    assert full.status_code == 422  # the other folder already holds 1
    assert _add(client, h, kind="paragraph", doc_id="1983_2_690_698", key="para-2").status_code == 422
    assert client.delete(f"/research/items/{item['id']}", headers=h).status_code == 204
    assert client.delete(f"/research/items/{item['id']}", headers=h).status_code == 404


def test_deleting_a_folder_deletes_its_items_and_a_user_takes_their_rows(client):
    h = _headers(client)
    folder = client.post("/research/folders", json={"name": "Temp"}, headers=h).json()
    _add(client, h, kind="judgment", doc_id="1983_2_690_698", folder_id=folder["id"])
    client.delete(f"/research/folders/{folder['id']}", headers=h)
    assert client.get("/research/saved", headers=h).json()["refs"] == {}
    _add(client, h, kind="judgment", doc_id="1983_2_690_698")
    with sqlite3.connect(auth.DB_PATH) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("DELETE FROM users WHERE username = 'anil_lawyer'")
        conn.commit()
        assert conn.execute("SELECT COUNT(*) FROM research_items").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM research_folders").fetchone()[0] == 0


# --- ownership ---------------------------------------------------------------------------------


def test_every_route_needs_a_login(client):
    for method, path in (("get", "/research/folders"), ("post", "/research/folders"), ("get", "/research/folders/1"),
                         ("patch", "/research/folders/1"), ("delete", "/research/folders/1"),
                         ("get", "/research/folders/1/export"), ("get", "/research/saved"),
                         ("post", "/research/items"), ("patch", "/research/items/1"), ("delete", "/research/items/1")):
        assert getattr(client, method)(path).status_code == 401, (method, path)


def test_another_users_folder_and_item_are_404(client):
    anil = _headers(client, "anil_lawyer", "lawyer")
    bina = _headers(client, "bina_student", "student")
    folder = client.post("/research/folders", json={"name": "Anil's"}, headers=anil).json()
    item = _add(client, anil, kind="judgment", doc_id="1983_2_690_698", folder_id=folder["id"]).json()["item"]
    bina_default = _default(client, bina)["id"]
    for method, path, body in (
        ("get", f"/research/folders/{folder['id']}", None),
        ("patch", f"/research/folders/{folder['id']}", {"name": "Mine now"}),
        ("delete", f"/research/folders/{folder['id']}", None),
        ("get", f"/research/folders/{folder['id']}/export", None),
        ("patch", f"/research/items/{item['id']}", {"note": "Mine now"}),
        ("patch", f"/research/items/{item['id']}", {"folder_id": bina_default}),
        ("delete", f"/research/items/{item['id']}", None),
    ):
        kwargs = {"headers": bina, **({"json": body} if body else {})}
        assert getattr(client, method)(path, **kwargs).status_code == 404, (method, path)
    # nor can Bina save into, or move into, Anil's folder
    assert _add(client, bina, kind="judgment", doc_id="1983_2_690_698", folder_id=folder["id"]).status_code == 404
    bina_item = _add(client, bina, kind="judgment", doc_id="1983_2_690_698").json()["item"]
    assert client.patch(f"/research/items/{bina_item['id']}", json={"folder_id": folder["id"]}, headers=bina).status_code == 404
    assert client.get("/research/saved", headers=bina).json()["refs"] == {
        "judgment:1983_2_690_698": {"item_id": bina_item["id"], "folder_id": bina_default}}
    assert client.get(f"/research/folders/{folder['id']}", headers=anil).json()["items"][0]["id"] == item["id"]


# --- views and the memo -------------------------------------------------------------------------


def test_mapping_cautions_from_the_section_checker():
    notes, warnings = research.mapping_cautions("303", "104")
    assert notes and "Mithu" in notes[0]
    assert any(w.startswith("Number 303 means different things: IPC 303 is") for w in warnings)
    notes, _ = research.mapping_cautions("304A", "106(1)")
    assert notes and "106(2)" in notes[0]
    assert research.mapping_cautions("307", "109") == ([], [])


def test_moved_paragraph(client):
    h = _headers(client)
    item = _add(client, h, kind="paragraph", doc_id="1983_2_690_698", key="para-2", note="Key holding.").json()["item"]
    with sqlite3.connect(auth.DB_PATH) as conn:
        conn.execute("UPDATE research_items SET para_hash = 'deadbeefdeadbeef' WHERE id = ?", (item["id"],))
        conn.commit()
    folder = _default(client, h)["id"]
    view = client.get(f"/research/folders/{folder}", headers=h).json()["items"][0]
    assert (view["moved"], view["excerpt"], view["citation"], view["note"]) == (
        True, None, "[1983] 2 S.C.R. 690, para 2", "Key holding.")
    text = client.get(f"/research/folders/{folder}/export", params={"format": "txt"}, headers=h).content.decode()
    assert research.MOVED_NOTE in text and "Cite as: [1983] 2 S.C.R. 690, para 2" in text
    assert "Your note: Key holding." in text and "2. Paragraph 2 on the right" not in text


def _fill(client, h):
    _add(client, h, kind="judgment", doc_id="1983_2_690_698", note="Whole judgment.")
    _add(client, h, kind="paragraph", doc_id="1983_2_690_698", key="para-3", note="The test.")
    _add(client, h, kind="mapping", ipc="303", bns="104", note="Struck down.")
    return _default(client, h)["id"]


def test_memo_txt(client):
    h = _headers(client)
    folder = _fill(client, h)
    response = client.get(f"/research/folders/{folder}/export", params={"format": "txt"}, headers=h)
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/plain")
    today = datetime.now().strftime("%Y-%m-%d")
    assert response.headers["content-disposition"] == f'attachment; filename="research_my-research_{today}.txt"'
    text = response.content.decode("utf-8")
    assert text.startswith("Research memo: My research\n")
    assert "Prepared on " in text and "Items: 3" in text
    assert "1. ANIL versus STATE OF BIHAR" in text and "Cite as: [1983] 2 S.C.R. 690\n" in text
    assert "2. ANIL versus STATE OF BIHAR" in text and "Cite as: [1983] 2 S.C.R. 690, para 3" in text
    assert "[para 3]\n3. Paragraph 3 on the right of private defence. The learned counsel" in text
    assert "3. IPC 303 → BNS 104" in text and "Status: " in text and "Mithu" in text
    assert "Caution: Number 303 means different things" in text
    for note in ("Your note: Whole judgment.", "Your note: The test.", "Your note: Struck down."):
        assert note in text
    assert jr.ATTRIBUTION in text and "CC-BY-4.0" in text and "(paras_v1)" in text


def test_memo_public_wording_and_docx(client):
    h = _headers(client, "pat_public", "public")
    folder = _fill(client, h)
    text = client.get(f"/research/folders/{folder}/export", params={"format": "txt"}, headers=h).content.decode()
    assert "ANIL" not in text.split("Cite as")[0]  # no party names in the headings
    assert "1. A Supreme Court judgment, decided 1983" in text and research.MEMO_PUBLIC_NOTE in text
    response = client.get(f"/research/folders/{folder}/export", params={"format": "docx"}, headers=h)
    assert response.status_code == 200 and response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    from docx import Document

    doc = Document(io.BytesIO(response.content))
    paragraphs = [p.text for p in doc.paragraphs]
    assert paragraphs[0] == "Research memo: My research"
    assert "1. A Supreme Court judgment, decided 1983" in paragraphs
    assert "Cite as: [1983] 2 S.C.R. 690, para 3" in paragraphs
    assert not any("ANIL" in p for p in paragraphs if p.startswith(("1.", "2.")) and "Paragraph" not in p)
    assert doc.core_properties.title == "Research memo: My research"
    assert any(jr.ATTRIBUTION in p for p in paragraphs)
    assert client.get(f"/research/folders/{folder}/export", params={"format": "pdf"}, headers=h).status_code == 422


def test_memo_file_name():
    day = datetime(2026, 12, 6)
    assert research.memo_file_name("Private defence: IPC 96-106", "docx", day) == "research_private-defence-ipc-96-106_2026-12-06.docx"
    assert research.memo_file_name("தனியார் பாதுகாப்பு", "txt", day) == "research_2026-12-06.txt"
    assert research.memo_file_name("!!!", "txt", day) == "research_2026-12-06.txt"
    assert research.memo_file_name("x" * 80, "txt", day) == f"research_{'x' * 40}_2026-12-06.txt"


def test_tamil_folder_export_name(client):
    h = _headers(client)
    folder = client.post("/research/folders", json={"name": "தனியார் பாதுகாப்பு"}, headers=h).json()
    response = client.get(f"/research/folders/{folder['id']}/export", params={"format": "txt"}, headers=h)
    today = datetime.now().strftime("%Y-%m-%d")
    assert response.headers["content-disposition"] == f'attachment; filename="research_{today}.txt"'
    assert response.content.decode().startswith("Research memo: தனியார் பாதுகாப்பு\n")
