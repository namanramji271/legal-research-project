"""GET /judgments/read (feat/judgment-reader P2): login for every role, 404s, the payload, and the
highlight from a chunk_id and/or a claim excerpt. A tiny corpus v2 in tmp_path stands in for
backend/data (not in CI); a temporary users DB; every Gemini entry point raises."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-for-judgment-reader")
os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")

import auth  # noqa: E402
import config  # noqa: E402
import documents  # noqa: E402
import gemini  # noqa: E402
import judgment_reader as jr  # noqa: E402
import qa  # noqa: E402

app = FastAPI()
app.include_router(auth.router)
app.include_router(jr.router)

ROLES = ("lawyer", "judge", "student", "public")
BODY = "The learned counsel for the appellant was heard at length on the\nfacts of the case and the evidence on record before us.\n"

NUMBERED_TEXT = ("ABID v. STATE OF U.P.\nJUDGMENT\n"
                 + "".join(f"{n}. Paragraph {n} on the right of private defence.\n{BODY}" for n in range(1, 6)))
LOST_ONE_TEXT = ("Ujjal Bhuyan, J.\nThis appeal is directed against the judgment.\n"
                 + "".join(f"{n}. Paragraph {n} of the appeal.\n{BODY}" for n in range(2, 8)))
PARTS_TEXT = ("BosE J.-The main question in this case is whe-\nther there is a right of private defence.\n"
              + "A communal riot broke out at Katni on the 5th of\nMarch, 1950, between some refugees.\n" * 8
              + "It was over.\n"
              + "From this place he went on to Subash Chowk, the\nlocality in which the shop is situate.\n" * 8)
NEXT_REPORT_TEXT = ("".join(f"{n}. Paragraph {n} of this judgment.\n{BODY}" for n in range(1, 5))
                    + "B.K.M Appeal dismissed.\nM.N. DAMANI\nv.\nS.K. SINHA AND ORS.\nMAY 2, 2001\n"
                    + "[D.P. MOHAPATRA AND SHIVARAJ V. PATIL, JJ.]\nCode of Criminal Procedure, 1973-Section 482.\n")

JUDGMENTS = [
    ("1990_1_12_20", "ABID versus STATE OF U. P.", "[1990] 1 S.C.R. 12", "12-01-1990", NUMBERED_TEXT),
    ("2024_2_668_684", "RAM SINGH versus THE STATE OF U.P.", "[2024] 2 S.C.R. 668", "16-02-2024", LOST_ONE_TEXT),
    ("1952_1_567_572", "AMJAD KHAN versus THE STATE", "[1952] 1 S.C.R. 567", "27-02-1952", PARTS_TEXT),
    ("2001_3_409_423", "RAJU versus STATE OF HARYANA", "[2001] 3 S.C.R. 409", "02-05-2001", NEXT_REPORT_TEXT),
]


def _record(doc_id, title, citation, date, text):
    return {"doc_id": doc_id, "case_name": f"{title} {citation}", "citation": citation, "title": title,
            "year": int(doc_id[:4]), "decision_date": date, "court": "Supreme Court of India",
            "headnote": f"Headnote of {title}.", "full_text": text, "ipc_sections": ["302", "97"],
            "bns_sections": [], "groups": [], "type": "in_scope", "tier": 1}


def _chunk(record, index, text):
    fields = {k: record[k] for k in ("bns_sections", "case_name", "citation", "court", "decision_date", "doc_id",
                                     "groups", "headnote", "ipc_sections", "tier", "title", "type", "year")}
    return {**fields, "chunk_id": f"{record['doc_id']}_c{index:03d}", "chunk_index": index, "n_chunks": 2,
            "cleaning": "v2", "text": " ".join(text.split())}


@pytest.fixture()
def corpus(tmp_path, monkeypatch):
    records = [_record(*j) for j in JUDGMENTS]
    numbered, _, _, next_report = records
    chunks = [
        _chunk(numbered, 0, "2. Paragraph 2 on the right of private defence. " + BODY + "3. Paragraph 3"),
        _chunk(numbered, 1, "4. Paragraph 4 on the right of private defence. " + BODY),
        _chunk(next_report, 0, "4. Paragraph 4 of this judgment. " + BODY + "B.K.M Appeal dismissed. M.N. DAMANI v. S.K. SINHA"),
        _chunk(next_report, 1, "S.K. SINHA AND ORS. MAY 2, 2001"),
        _chunk(next_report, 4, "M.N. DAMANI v. S.K. SINHA AND ORS. MAY 2, 2001 [D.P. MOHAPATRA AND SHIVARAJ V. PATIL, JJ.] "
                               "Code of Criminal Procedure, 1973-Section 482."),
    ]
    (tmp_path / "judgments.jsonl").write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")
    (tmp_path / "chunks.jsonl").write_text("\n".join(json.dumps(c) for c in chunks), encoding="utf-8")
    paths = dataclasses.replace(config.corpus_paths("v2", "exclude"), judgments=tmp_path / "judgments.jsonl",
                                chunks=tmp_path / "chunks.jsonl")
    monkeypatch.setattr(config, "corpus_paths", lambda *a, **k: paths)
    for cached in (documents._load_judgments_index_for, jr._parsed, jr._chunk_texts, jr._other_report_from):
        cached.cache_clear()
    jr._in_other_report.clear()
    yield tmp_path
    for cached in (documents._load_judgments_index_for, jr._parsed, jr._chunk_texts, jr._other_report_from):
        cached.cache_clear()
    jr._in_other_report.clear()


@pytest.fixture(autouse=True)
def no_gemini(monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("Gemini must not be called by the judgment reader")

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
    client.post("/auth/signup", json={"username": f"reader_{role}", "password": password, "role": role})
    token = client.post("/auth/login", json={"username": f"reader_{role}", "password": password}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _read(client, role="lawyer", **params):
    return client.get("/judgments/read", params=params, headers=_headers(client, role))


def test_without_a_login_it_is_401(client):
    assert client.get("/judgments/read", params={"doc_id": "1990_1_12_20"}).status_code == 401
    junk = {"Authorization": "Bearer junk"}
    assert client.get("/judgments/read", params={"doc_id": "1990_1_12_20"}, headers=junk).status_code == 401


@pytest.mark.parametrize("role", ROLES)
def test_every_role_can_read_and_gets_the_same_payload(client, role):
    response = _read(client, role, doc_id="1990_1_12_20")
    assert response.status_code == 200
    body = response.json()
    lawyer = _read(client, "lawyer", doc_id="1990_1_12_20").json()
    assert body == lawyer  # names are hidden for public in the UI, as on Ask (see AGENTS.md)


def test_payload_shape(client):
    body = _read(client, doc_id="1990_1_12_20").json()
    assert set(body) == {"splitter_version", "doc_id", "case_name", "title", "citation", "year", "court",
                         "ipc_sections", "bns_sections", "bns_equivalents", "headnote", "numbering", "opinions",
                         "para_1_marked", "has_other_report", "page_range", "paragraphs", "attribution",
                         "highlight"}
    assert body["splitter_version"] == jr.SPLITTER_VERSION == "paras_v1"
    assert (body["citation"], body["year"], body["numbering"], body["para_1_marked"]) == (
        "[1990] 1 S.C.R. 12", 1990, "court", True)
    assert body["headnote"] == "Headnote of ABID versus STATE OF U. P.."
    assert body["attribution"] == "Source: Dattam Labs / AWS Open Data, CC-BY-4.0"
    assert body["highlight"] is None and body["has_other_report"] is False
    assert [e["bns"] for e in body["bns_equivalents"]] == ["103(1)", "35"]
    para = body["paragraphs"][3]
    assert set(para) == {"key", "kind", "n", "n_to", "opinion", "label", "page_from", "page_to", "text", "pinpoint"}
    assert (para["key"], para["label"], para["pinpoint"]) == ("para-3", "para 3", "[1990] 1 S.C.R. 12, para 3")
    assert para["text"].startswith("3. Paragraph 3 on the right of private defence. The learned counsel")


def test_case_name_works_like_doc_id(client):
    by_case = _read(client, case="ABID versus STATE OF U. P. [1990] 1 S.C.R. 12").json()
    assert by_case == _read(client, doc_id="1990_1_12_20").json()


def test_para_1_not_marked_and_unnumbered_judgments(client):
    lost = _read(client, doc_id="2024_2_668_684").json()
    assert lost["numbering"] == "court" and lost["para_1_marked"] is False
    assert lost["paragraphs"][0]["kind"] == "intro" and lost["paragraphs"][0]["pinpoint"] == "[2024] 2 S.C.R. 668"
    parts = _read(client, doc_id="1952_1_567_572").json()
    assert parts["numbering"] == "parts" and parts["para_1_marked"] is None
    assert parts["paragraphs"][0]["label"] == "part 1"
    assert parts["paragraphs"][0]["text"].startswith("BosE J.-The main question in this case is whether")


@pytest.mark.parametrize("params, status", [
    ({"doc_id": "1999_1_1_2"}, 404),
    ({"case": "NOBODY versus NOBODY [1999] 1 S.C.R. 1"}, 404),
    ({}, 422),
    ({"doc_id": "1990_1_12_20", "case": "ABID versus STATE OF U. P. [1990] 1 S.C.R. 12"}, 422),
    ({"doc_id": "1990_1_12_20", "excerpt": "x" * (jr.EXCERPT_MAX_CHARS + 1)}, 422),
    ({"doc_id": "x" * 65}, 422),
])
def test_bad_requests(client, params, status):
    response = _read(client, **params)
    assert response.status_code == status
    if status == 404:
        assert response.json()["detail"] == documents.NO_SUCH_JUDGMENT


def test_v1_corpus_is_404(client, monkeypatch):
    paths = dataclasses.replace(config.corpus_paths(), version="v1")  # CORPUS_VERSION=v1
    monkeypatch.setattr(config, "corpus_paths", lambda *a, **k: paths)
    response = _read(client, doc_id="1990_1_12_20")
    assert response.status_code == 404 and response.json()["detail"] == jr.NOT_V2


def test_excerpt_bound_is_the_ask_question_bound():
    assert jr.EXCERPT_MAX_CHARS == qa.QUESTION_MAX_CHARS


def test_highlight_from_a_chunk_id(client):
    body = _read(client, doc_id="1990_1_12_20", chunk_id="1990_1_12_20_c000").json()
    h = body["highlight"]
    assert (h["found"], h["source"], h["first_key"], h["in_other_report"]) == (True, "chunk", "para-2", False)
    assert [r["key"] for r in h["ranges"]] == ["para-2", "para-3"]
    paras = {p["key"]: p for p in body["paragraphs"]}
    first, last = h["ranges"]
    assert paras["para-2"]["text"][first["from"]:first["to"]].startswith("2. Paragraph 2 on the right")
    assert paras["para-3"]["text"][last["from"]:last["to"]] == "3. Paragraph 3"


def test_highlight_from_a_claim_excerpt_inside_its_chunk(client):
    excerpt = "…heard at length on the facts of the case…"
    h = _read(client, doc_id="1990_1_12_20", chunk_id="1990_1_12_20_c001", excerpt=excerpt).json()["highlight"]
    assert (h["found"], h["source"], h["first_key"]) == (True, "excerpt", "para-4")
    # the same words open para 1 when there is no chunk to search inside
    alone = _read(client, doc_id="1990_1_12_20", excerpt=excerpt).json()["highlight"]
    assert (alone["source"], alone["first_key"]) == ("excerpt", "para-1")


def test_an_excerpt_not_in_its_chunk_falls_back_to_the_chunk(client):
    h = _read(client, doc_id="1990_1_12_20", chunk_id="1990_1_12_20_c001",
              excerpt="words that never appear").json()["highlight"]
    assert (h["found"], h["source"], h["first_key"]) == (True, "chunk", "para-4")


@pytest.mark.parametrize("params, reason", [
    ({"chunk_id": "1990_1_12_20_c999"}, "chunk_not_found"),
    ({"chunk_id": "2001_3_409_423_c000"}, "chunk_not_in_this_judgment"),
    ({"excerpt": "words that never appear"}, "text_not_found"),
])
def test_highlight_not_found_still_returns_the_judgment(client, params, reason):
    response = _read(client, doc_id="1990_1_12_20", **params)
    assert response.status_code == 200 and response.json()["paragraphs"]
    h = response.json()["highlight"]
    assert (h["found"], h["reason"], h["ranges"]) == (False, reason, [])


def test_highlight_reaching_into_the_next_report_says_so(client):
    body = _read(client, doc_id="2001_3_409_423", chunk_id="2001_3_409_423_c000").json()
    assert body["has_other_report"] is True
    other = body["paragraphs"][-1]
    assert (other["kind"], other["key"], other["label"], other["pinpoint"]) == ("other_report", "other-report", "", None)
    h = body["highlight"]
    assert (h["in_other_report"], h["only_other_report"]) == (True, False)
    assert [r["key"] for r in h["ranges"]][-1] == "other-report"
    only = _read(client, doc_id="2001_3_409_423", chunk_id="2001_3_409_423_c001").json()["highlight"]
    assert (only["found"], only["in_other_report"], only["only_other_report"]) == (True, True, True)


def test_reading_writes_nothing_to_the_corpus(client, corpus):
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in corpus.glob("*.jsonl")}
    for doc_id, *_ in JUDGMENTS:
        assert _read(client, doc_id=doc_id, excerpt="Paragraph 2").status_code == 200
    after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in corpus.glob("*.jsonl")}
    assert before == after
    assert sorted(p.name for p in corpus.iterdir()) == ["chunks.jsonl", "judgments.jsonl", "users_test.db"]


# --- from_other_report (P4): display-only flag on /search results and /ask source_details -------

RAJU_TAIL = "M.N. DAMANI v. S.K. SINHA AND ORS. MAY 2, 2001 [D.P. MOHAPATRA AND SHIVARAJ V. PATIL, JJ.] Code of Criminal Procedure, 1973-Section 482."
RAJU_OWN = "4. Paragraph 4 of this judgment. " + " ".join(BODY.split()) + " B.K.M Appeal dismissed. M.N. DAMANI v. S.K. SINHA"


def test_from_other_report_chunk_in_the_next_reports_text(corpus):
    assert jr.doc_id_of("2001_3_409_423_c004") == "2001_3_409_423"
    assert jr.doc_id_of("S_2003_3_528_537_c006") == "S_2003_3_528_537"
    assert jr.from_other_report("2001_3_409_423_c004", RAJU_TAIL) is True
    # mostly the judgment's own text, touching the next report at its end: not flagged
    assert jr.from_other_report("2001_3_409_423_c000", RAJU_OWN) is False
    assert jr.from_other_report("1990_1_12_20_c000", "2. Paragraph 2 on the right of private defence.") is False


@pytest.mark.parametrize("chunk_id, text", [
    (None, RAJU_TAIL), ("", RAJU_TAIL), ("2001_3_409_423_c004", None), ("not a chunk id", RAJU_TAIL),
    ("1999_1_1_2_c000", RAJU_TAIL),  # no such judgment
    ("2001_3_409_423_c004", "words that are not in the judgment at all"),
])
def test_from_other_report_is_false_when_unknown(corpus, chunk_id, text):
    assert jr.from_other_report(chunk_id, text) is False


def test_from_other_report_is_false_on_v1_and_without_a_corpus(corpus, monkeypatch, tmp_path):
    v1 = dataclasses.replace(config.corpus_paths(), version="v1")
    monkeypatch.setattr(config, "corpus_paths", lambda *a, **k: v1)
    assert jr.from_other_report("2001_3_409_423_c004", RAJU_TAIL) is False
    missing = dataclasses.replace(v1, version="v2", judgments=tmp_path / "missing.jsonl")
    monkeypatch.setattr(config, "corpus_paths", lambda *a, **k: missing)
    documents._load_judgments_index_for.cache_clear()
    assert jr.from_other_report("2001_3_409_423_c004", RAJU_TAIL) is False


def test_source_details_and_search_carry_the_flag(corpus, monkeypatch):
    import search

    chunks = [
        {"case_name": "RAJU versus STATE OF HARYANA [2001] 3 S.C.R. 409", "court": "Supreme Court of India",
         "year": 2001, "ipc_sections": ["302"], "snippet": RAJU_TAIL[:200], "chunk_text": RAJU_TAIL,
         "chunk_id": "2001_3_409_423_c004", "score": 9.0},
        {"case_name": "ABID versus STATE OF U. P. [1990] 1 S.C.R. 12", "court": "Supreme Court of India",
         "year": 1990, "ipc_sections": ["302"], "snippet": "Paragraph 2", "chunk_id": "1990_1_12_20_c000",
         "chunk_text": "2. Paragraph 2 on the right of private defence.", "score": 5.0},
    ]
    details = qa.source_details(chunks)
    assert [(d["chunk_id"], d["from_other_report"]) for d in details] == [
        ("2001_3_409_423_c004", True), ("1990_1_12_20_c000", False)]
    monkeypatch.setattr(search, "retrieve_cases", lambda q, n: [dict(c) for c in chunks])
    monkeypatch.setattr(search, "bm25_search", lambda q, n_results: [])
    monkeypatch.setattr(search, "search_judgments", lambda q, n: [])
    results = search.search(q="cheque complaint", n_results=5, user=None)
    assert [(r["chunk_id"], r["from_other_report"]) for r in results] == [
        ("2001_3_409_423_c004", True), ("1990_1_12_20_c000", False)]
    assert all("chunk_text" not in r for r in results)


def test_build_prompt_ignores_the_flag(corpus):
    chunks = [{"case_name": "RAJU versus STATE OF HARYANA [2001] 3 S.C.R. 409", "court": "SC", "year": 2001,
               "ipc_sections": ["302"], "snippet": RAJU_TAIL, "chunk_text": RAJU_TAIL, "chunk_id": "2001_3_409_423_c004"}]
    flagged = [dict(c, from_other_report=True) for c in chunks]
    for mode in ("full", "snippet"):
        assert qa.build_prompt("q?", flagged, context_mode=mode).encode() == qa.build_prompt("q?", chunks, context_mode=mode).encode()


REAL_JUDGMENTS = BACKEND_DIR / "data" / "corpora" / "v2" / "judgments.jsonl"
REAL_CHUNKS = BACKEND_DIR / "data" / "corpora" / "v2" / "chunks.jsonl"


@pytest.mark.skipif(not (REAL_JUDGMENTS.exists() and REAL_CHUNKS.exists()), reason="corpus v2 is not on this machine")
@pytest.mark.parametrize("chunk_id, expected", [
    ("2001_3_409_423_c004", True),   # M.N. Damani v. S.K. Sinha, printed after Raju in the report
    ("2001_3_409_423_c001", False),  # Raju's own text
    ("2001_3_409_423_c003", False),  # mostly Raju (17% in the next report)
    ("S_2003_3_528_537_c006", True),
])
def test_from_other_report_on_the_real_corpus(monkeypatch, chunk_id, expected):
    """Read-only, through the app's loaders (config.corpus_paths, documents, corpus.v2_records)."""
    real = config.corpus_paths("v2", "exclude")
    monkeypatch.setattr(config, "corpus_paths", lambda *a, **k: real)
    for cached in (documents._load_judgments_index_for, jr._parsed, jr._chunk_texts, jr._other_report_from):
        cached.cache_clear()
    jr._in_other_report.clear()
    text = jr._chunk_texts(str(real.chunks))[chunk_id][1]
    assert jr.from_other_report(chunk_id, text) is expected
