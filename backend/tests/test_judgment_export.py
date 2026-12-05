"""GET /judgments/export (feat/judgment-reader P5): a whole judgment or chosen blocks as .docx or
.txt. The tiny corpus v2 of test_judgment_reader_route.py in tmp_path stands in for backend/data;
a temporary users DB; every Gemini entry point raises."""

from __future__ import annotations

import dataclasses
import io
import json
import os
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
for path in (BACKEND_DIR, TESTS_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-for-judgment-export")
os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")

import auth  # noqa: E402
import config  # noqa: E402
import documents  # noqa: E402
import gemini  # noqa: E402
import judgment_export as je  # noqa: E402
import judgment_reader as jr  # noqa: E402
import qa  # noqa: E402
from docx import Document  # noqa: E402
from test_judgment_reader_route import JUDGMENTS, _record  # noqa: E402

app = FastAPI()
app.include_router(auth.router)
app.include_router(je.router)

ROLES = ("lawyer", "judge", "student", "public")
ATTRIBUTION = "Source: Dattam Labs / AWS Open Data, CC-BY-4.0"
NEXT_REPORT_WORDS = ("DAMANI", "SINHA", "Section 482")
# A judgment with two opinions; the second opinion's paragraphs restart at 1 after the judge's name.
TWO_OPINIONS = ("".join(f"{n}. Paragraph {n} of the first opinion.\nThe facts are stated above in detail here.\n"
                        for n in range(1, 5))
                + "K. RAMASWAMY, J.\n"
                + "".join(f"{n}. Paragraph {n} of the second opinion.\nI agree with the conclusion reached.\n"
                          for n in range(1, 4)))


@pytest.fixture()
def corpus(tmp_path, monkeypatch):
    records = [_record(*j) for j in JUDGMENTS]
    records.append(_record("1994_1_100_110", "MOHAN versus STATE OF KERALA", "[1994] 1 S.C.R. 100", "03-01-1994",
                           TWO_OPINIONS))
    (tmp_path / "judgments.jsonl").write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")
    (tmp_path / "chunks.jsonl").write_text("", encoding="utf-8")
    paths = dataclasses.replace(config.corpus_paths("v2", "exclude"), judgments=tmp_path / "judgments.jsonl",
                                chunks=tmp_path / "chunks.jsonl")
    monkeypatch.setattr(config, "corpus_paths", lambda *a, **k: paths)
    caches = (documents._load_judgments_index_for, jr._parsed, jr._chunk_texts, jr._other_report_from)
    for cached in caches:
        cached.cache_clear()
    yield tmp_path
    for cached in caches:
        cached.cache_clear()


@pytest.fixture(autouse=True)
def no_gemini(monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("Gemini must not be called by the judgment export")

    for module, name in ((gemini, "generate_text"), (gemini, "cached_generate"), (gemini, "request"),
                         (qa, "_gemini_generate"), (qa, "_call_gemini_with_retry"), (documents, "summarize_case")):
        monkeypatch.setattr(module, name, boom)


@pytest.fixture()
def client(tmp_path, monkeypatch, corpus):
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "users_test.db")
    auth.init_users_db()
    return TestClient(app)


def _headers(client, role):
    password = "a-long-passphrase-1"
    client.post("/auth/signup", json={"username": f"export_{role}", "password": password, "role": role})
    token = client.post("/auth/login", json={"username": f"export_{role}", "password": password}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _get(client, role, **params):
    return client.get("/judgments/export", params=params, headers=_headers(client, role))


def _docx_text(content: bytes) -> tuple[list[tuple[str, str]], Document]:
    """(style name, text) per paragraph, and the document."""
    document = Document(io.BytesIO(content))
    return [(p.style.name, p.text) for p in document.paragraphs], document


# --- whole judgment ---------------------------------------------------------------------------


def test_whole_txt_has_citation_pinpoints_labelled_headnote_and_attribution(client):
    response = _get(client, "lawyer", doc_id="1990_1_12_20", format="txt")
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/plain; charset=utf-8"
    assert response.headers["content-disposition"] == 'attachment; filename="1990_1_12_20.txt"'
    assert response.headers["cache-control"] == "no-store"
    text = response.content.decode("utf-8")
    lines = text.splitlines()
    assert lines[0] == "ABID versus STATE OF U. P."
    assert "Citation: [1990] 1 S.C.R. 12" in lines
    assert "Court: Supreme Court of India" in lines
    assert "Decided: 1990" in lines
    head = lines.index(je.HEADNOTE_HEADING)
    assert lines[head + 3] == "Headnote of ABID versus STATE OF U. P.."
    for n in range(1, 6):
        assert f"[para {n}]" in lines
        assert f"Cite as: [1990] 1 S.C.R. 12, para {n}" in lines
    assert lines.index("[para 1]") < lines.index("[para 5]")
    assert lines[-2:] == [ATTRIBUTION, "Paragraphs as LexBridge reads them (paras_v1)."]
    assert lines.index(je.HEADNOTE_HEADING) < lines.index("[para 1]") < lines.index(ATTRIBUTION)


def test_whole_docx_parses_back_with_the_same_content(client):
    response = _get(client, "judge", doc_id="1990_1_12_20", format="docx")
    assert response.status_code == 200
    assert response.headers["content-type"] == je.MEDIA_TYPES["docx"]
    assert response.headers["content-disposition"] == 'attachment; filename="1990_1_12_20.docx"'
    paragraphs, document = _docx_text(response.content)
    texts = [t for _, t in paragraphs]
    assert paragraphs[0] == ("Heading 1", "ABID versus STATE OF U. P.")
    assert "Citation: [1990] 1 S.C.R. 12" in texts
    assert ("Heading 2", je.HEADNOTE_HEADING) in paragraphs
    assert "Headnote of ABID versus STATE OF U. P.." in texts
    for n in range(1, 6):
        assert ("Heading 3", f"para {n}") in paragraphs
        assert f"Cite as: [1990] 1 S.C.R. 12, para {n}" in texts
    assert any(t.startswith("3. Paragraph 3 on the right of private defence.") for t in texts)
    assert texts[-2:] == [ATTRIBUTION, "Paragraphs as LexBridge reads them (paras_v1)."]
    assert document.core_properties.title == "ABID versus STATE OF U. P."
    assert document.core_properties.author == "LexBridge"


def test_docx_and_txt_say_the_same_things(client):
    txt = _get(client, "lawyer", doc_id="1952_1_567_572", format="txt").content.decode("utf-8")
    paragraphs, _ = _docx_text(_get(client, "lawyer", doc_id="1952_1_567_572", format="docx").content)
    for _, text in paragraphs:
        assert text in txt


def test_every_block_is_exported_once_in_order(client):
    payload = jr.reader_payload(*jr._parsed(str(jr._judgments_path()), "1952_1_567_572")[:2])
    text = _get(client, "student", doc_id="1952_1_567_572", format="txt").content.decode("utf-8")
    at = -1
    for p in payload["paragraphs"]:
        index = text.find(p["text"])
        assert index > at and text.count(p["text"]) == 1
        at = index


def test_parts_note_and_page_pinpoints(client):
    text = _get(client, "lawyer", doc_id="1952_1_567_572", format="txt").content.decode("utf-8")
    assert je.PARTS_NOTE in text
    assert "[part 1]" in text
    assert "para 1" not in text
    assert je.PARA_1_NOTE not in text


def test_para_1_note_where_the_scan_lost_it(client):
    text = _get(client, "lawyer", doc_id="2024_2_668_684", format="txt").content.decode("utf-8")
    assert je.PARA_1_NOTE in text
    assert "[Opening of the judgment]" in text
    assert "[para 2]" in text
    assert je.PARTS_NOTE not in text


def test_separate_opinion_gets_a_heading_and_opinion_pinpoints(client):
    text = _get(client, "lawyer", doc_id="1994_1_100_110", format="txt").content.decode("utf-8")
    lines = text.splitlines()
    assert "Opinion 2" in lines
    assert "[opinion 2, para 1]" in lines
    assert "Cite as: [1994] 1 S.C.R. 100, opinion 2, para 1" in lines
    assert "Cite as: [1994] 1 S.C.R. 100, opinion 1, para 1" in lines
    assert lines.index("[para 4]") < lines.index("Opinion 2") < lines.index("[opinion 2, para 1]")


# --- other_report ------------------------------------------------------------------------------


@pytest.mark.parametrize("fmt", ["txt", "docx"])
def test_other_report_text_is_never_exported(client, fmt):
    response = _get(client, "lawyer", doc_id="2001_3_409_423", format=fmt)
    assert response.status_code == 200
    if fmt == "txt":
        text = response.content.decode("utf-8")
    else:
        text = "\n".join(t for _, t in _docx_text(response.content)[0])
    for word in NEXT_REPORT_WORDS:
        assert word not in text
    assert je.OTHER_REPORT_NOTE in text
    assert "[para 4]" in text or "para 4" in text


def test_other_report_cannot_be_selected(client):
    response = _get(client, "lawyer", doc_id="2001_3_409_423", format="txt", keys="para-1,other-report")
    assert response.status_code == 422
    assert "another judgment" in response.json()["detail"]


def test_no_other_report_note_when_there_is_none(client):
    text = _get(client, "lawyer", doc_id="1990_1_12_20", format="txt").content.decode("utf-8")
    assert je.OTHER_REPORT_NOTE not in text


# --- selected blocks ---------------------------------------------------------------------------


@pytest.mark.parametrize("fmt", ["txt", "docx"])
def test_selected_blocks_only_in_judgment_order(client, fmt):
    response = _get(client, "lawyer", doc_id="1990_1_12_20", format=fmt, keys="para-4,para-2")
    assert response.status_code == 200
    assert response.headers["content-disposition"] == f'attachment; filename="1990_1_12_20_selected.{fmt}"'
    if fmt == "txt":
        text = response.content.decode("utf-8")
    else:
        text = "\n".join(t for _, t in _docx_text(response.content)[0])
    assert "Paragraph 2 on the right" in text and "Paragraph 4 on the right" in text
    for n in (1, 3, 5):
        assert f"Paragraph {n} on the right" not in text
        assert f"para {n}" not in text
    assert text.index("Paragraph 2 on the right") < text.index("Paragraph 4 on the right")
    assert "Cite as: [1990] 1 S.C.R. 12, para 2" in text
    assert "Selected passages: 2 of 6" in text  # intro + paras 1-5
    assert je.HEADNOTE_HEADING not in text and "Headnote of" not in text
    assert ATTRIBUTION in text
    assert "Citation: [1990] 1 S.C.R. 12" in text


def test_selection_of_the_opening_block(client):
    text = _get(client, "lawyer", doc_id="2024_2_668_684", format="txt", keys="intro").content.decode("utf-8")
    assert "[Opening of the judgment]" in text
    assert "This appeal is directed against the judgment." in text
    assert "Paragraph 2 of the appeal" not in text


# --- public role -------------------------------------------------------------------------------


@pytest.mark.parametrize("fmt", ["txt", "docx"])
def test_public_export_has_no_party_names(client, fmt, corpus):
    # A headnote without the parties' names, so any name in the file would come from the heading.
    path = corpus / "judgments.jsonl"
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    for record in records:
        record["headnote"] = "The right of private defence was considered."
    path.write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")
    documents._load_judgments_index_for.cache_clear()
    jr._parsed.cache_clear()

    response = _get(client, "public", doc_id="1952_1_567_572", format=fmt)
    assert response.status_code == 200
    assert response.headers["content-disposition"] == f'attachment; filename="1952_1_567_572.{fmt}"'
    if fmt == "txt":
        text = response.content.decode("utf-8")
        assert text.splitlines()[0] == "A Supreme Court judgment, decided 1952"
    else:
        paragraphs, document = _docx_text(response.content)
        text = "\n".join(t for _, t in paragraphs)
        assert paragraphs[0] == ("Heading 1", "A Supreme Court judgment, decided 1952")
        props = document.core_properties
        assert props.title == "A Supreme Court judgment, decided 1952"
        assert all(w not in (props.title + props.author + props.subject + props.keywords).upper()
                   for w in ("AMJAD", "KHAN"))
    for word in ("AMJAD", "Amjad", "KHAN", "versus"):
        assert word not in text
    assert je.PUBLIC_NOTE in text
    assert "Citation: [1952] 1 S.C.R. 567" in text
    assert "Cite as: [1952] 1 S.C.R. 567" in text


def test_public_heading_leaves_names_out_even_when_the_text_has_them(client):
    text = _get(client, "public", doc_id="1990_1_12_20", format="txt").content.decode("utf-8")
    head = text.split(je.HEADNOTE_HEADING)[0]
    assert "ABID" not in head and "STATE OF U" not in head
    assert head.startswith("A Supreme Court judgment, decided 1990\n")


# --- bad requests ------------------------------------------------------------------------------


@pytest.mark.parametrize("keys", [
    "para-99",  # not in this judgment
    "part-1",  # a parts key in a court-numbered judgment
    "para-1,para-1",  # chosen twice
    "",  # empty
    "para-1,",  # empty item
    "para-1;para-2",  # wrong separator
    "PARA-1",
    "../etc",
    ",".join(["para-1"] * (je.MAX_EXPORT_KEYS + 1)),  # over the cap
])
def test_bad_keys_are_422(client, keys):
    response = _get(client, "lawyer", doc_id="1990_1_12_20", format="txt", keys=keys)
    assert response.status_code == 422, keys


def test_keys_string_over_the_bound_is_422(client):
    response = _get(client, "lawyer", doc_id="1990_1_12_20", format="txt", keys="x" * (je.KEYS_MAX_CHARS + 1))
    assert response.status_code == 422


@pytest.mark.parametrize("params", [
    {"doc_id": "1990_1_12_20", "format": "pdf"},
    {"doc_id": "../1990_1_12_20", "format": "txt"},
    {"doc_id": "1990 1 12 20", "format": "txt"},
    {"doc_id": "x" * 65, "format": "txt"},
    {"format": "txt"},
])
def test_bad_doc_id_or_format_is_422(client, params):
    response = client.get("/judgments/export", params=params, headers=_headers(client, "lawyer"))
    assert response.status_code == 422


def test_unknown_judgment_is_404(client):
    assert _get(client, "lawyer", doc_id="1999_1_1_9", format="txt").status_code == 404


def test_corpus_v1_is_404(client, monkeypatch):
    paths = dataclasses.replace(config.corpus_paths(), version="v1")
    monkeypatch.setattr(config, "corpus_paths", lambda *a, **k: paths)
    assert _get(client, "lawyer", doc_id="1990_1_12_20", format="txt").status_code == 404


def test_login_needed(client):
    assert client.get("/judgments/export", params={"doc_id": "1990_1_12_20", "format": "txt"}).status_code == 401


@pytest.mark.parametrize("role", ROLES)
def test_every_role_can_export(client, role):
    for fmt in ("txt", "docx"):
        assert _get(client, role, doc_id="1990_1_12_20", format=fmt).status_code == 200


def test_default_format_is_docx(client):
    response = _get(client, "lawyer", doc_id="1990_1_12_20")
    assert response.headers["content-disposition"] == 'attachment; filename="1990_1_12_20.docx"'


def test_xml_invalid_characters_are_dropped(client, corpus):
    path = corpus / "judgments.jsonl"
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    records[0]["full_text"] = records[0]["full_text"].replace("Paragraph 3 on", "Paragraph 3\x0c\x01 on")
    path.write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")
    documents._load_judgments_index_for.cache_clear()
    jr._parsed.cache_clear()
    response = _get(client, "lawyer", doc_id="1990_1_12_20", format="docx")
    assert response.status_code == 200
    texts = [t for _, t in _docx_text(response.content)[0]]
    assert any(t.startswith("3. Paragraph 3") and "on the right" in t for t in texts)
    assert not any("" in t for t in texts)


def test_export_route_is_registered_in_the_app(monkeypatch):
    import importlib

    # main.py checks the built corpus at import; CI has none (as tests/test_app_config.py does).
    monkeypatch.setattr(config, "check_corpus_built", lambda *args, **kwargs: None)
    import main

    main = importlib.reload(main)
    assert "/judgments/export" in main.app.openapi()["paths"]


def test_docx_headnote_keeps_its_lines_in_one_paragraph_per_block(client, corpus):
    path = corpus / "judgments.jsonl"
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    records[0]["headnote"] = "ABID\nv.\nSTATE OF U.P.\n\nPenal Code, 1860-s. 302:\nHeld, the appeal fails."
    path.write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")
    documents._load_judgments_index_for.cache_clear()
    jr._parsed.cache_clear()
    texts = [t for _, t in _docx_text(_get(client, "lawyer", doc_id="1990_1_12_20", format="docx").content)[0]]
    start = texts.index(je.HEADNOTE_HEADING)
    assert texts[start + 1:start + 3] == ["ABID\nv.\nSTATE OF U.P.", "Penal Code, 1860-s. 302:\nHeld, the appeal fails."]
    txt = _get(client, "lawyer", doc_id="1990_1_12_20", format="txt").content.decode("utf-8")
    assert "ABID\nv.\nSTATE OF U.P.\n\nPenal Code, 1860-s. 302:\nHeld, the appeal fails." in txt
