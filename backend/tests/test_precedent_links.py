"""Cites / cited by (feat/precedent-links): citation parsing, matching to the collection, cited-by
symmetry and GET /judgments/{doc_id}/links. A tiny corpus v2 in tmp_path stands in for
backend/data (not in CI); a temporary users DB; every Gemini entry point raises."""

from __future__ import annotations

import dataclasses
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

os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-for-precedent-links")
os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")

import auth  # noqa: E402
import config  # noqa: E402
import documents  # noqa: E402
import gemini  # noqa: E402
import judgment_reader as jr  # noqa: E402
import precedent_links as pl  # noqa: E402
import qa  # noqa: E402

app = FastAPI()
app.include_router(auth.router)
app.include_router(pl.router)


# --- parsing -----------------------------------------------------------------------------------


def _one(text):
    found = pl.parse_citations(text)
    assert len(found) == 1, (text, found)
    return found[0]


@pytest.mark.parametrize("text, normalised, pinpoint", [
    ("[1983] 2 S.C.R. 690", "[1983] 2 S.C.R. 690", None),
    ("(1983) 2 SCR 690", "[1983] 2 S.C.R. 690", None),
    ("[1983] 2 SCR 690", "[1983] 2 S.C.R. 690", None),
    ("[ 1983 ] 2 S. C. R. 690", "[1983] 2 S.C.R. 690", None),
    ("(1983) 2 S.C.R 690", "[1983] 2 S.C.R. 690", None),
    ("[1983] 2 S.C.R.\n690", "[1983] 2 S.C.R. 690", None),
    ("[1983]2SCR 690", "[1983] 2 S.C.R. 690", None),
    ("1983 (2) SCR 690", "[1983] 2 S.C.R. 690", None),
    ("(1983 (2) SCR 690)", "[1983] 2 S.C.R. 690", None),
    ("(2015] 7 S.C.R. 36", "[2015] 7 S.C.R. 36", None),
    ("[2007) 9 S.C.R. 92", "[2007] 9 S.C.R. 92", None),
    ("[1953] S.C.R. 94", "[1953] S.C.R. 94", None),
    ("(1952 SCR 193)", "[1952] S.C.R. 193", None),
    ("[1997] Supp. 4 S.C.R. 276", "[1997] Supp. 4 S.C.R. 276", None),
    ("(1997) SUPP. 4 S.C.R. 276", "[1997] Supp. 4 S.C.R. 276", None),
    ("[2001] 4 Supp. SCR 263", "[2001] Supp. 4 S.C.R. 263", None),
    ("[2003] Suppl. 6 SCR 910", "[2003] Supp. 6 S.C.R. 910", None),
    ("1966 Supp SCR 230", "[1966] Supp. S.C.R. 230", None),
    ("[1962] Supp. 1. S.C.R. 49", "[1962] Supp. 1 S.C.R. 49", None),
    # OCR: a closing bracket read as 1 / j, a volume read as I or l
    ("[19611 3 S.C.R. 440", "[1961] 3 S.C.R. 440", None),
    ("[1962j Supp 3 S.C.R. 848", "[1962] Supp. 3 S.C.R. 848", None),
    ("[1965] I S.C.R. 287", "[1965] 1 S.C.R. 287", None),
    ("(1964] l SCR 678", "[1964] 1 S.C.R. 678", None),
    ("1989 (I) SCR 130", "[1989] 1 S.C.R. 130", None),
    # pinpoints
    ("[1953] S.C.R. 94, 102", "[1953] S.C.R. 94", 102),
    ("[1983] 2 S.C.R. 680 at p. 685", "[1983] 2 S.C.R. 680", 685),
    ("[1983] 2 S.C.R. 680, at 685", "[1983] 2 S.C.R. 680", 685),
])
def test_scr_variants(text, normalised, pinpoint):
    c = _one(text)
    assert (c.reporter, c.normalised, c.pinpoint) == ("SCR", normalised, pinpoint)


@pytest.mark.parametrize("text, reporter, normalised", [
    ("AIR 1957 SC 366", "AIR", "AIR 1957 SC 366"),
    ("A.I.R. 1953 S.C. 364", "AIR", "AIR 1953 SC 364"),
    ("AIR (1983) SC 164", "AIR", "AIR 1983 SC 164"),
    ("AIR\n1957 SC 366", "AIR", "AIR 1957 SC 366"),
    ("AIR 1973 Ori 123", "AIR", "AIR 1973 Ori 123"),
    ("(1983) 2 SCC 690", "SCC", "(1983) 2 SCC 690"),
    ("[1984] 4 SCC 116", "SCC", "(1984) 4 SCC 116"),
    ("2010 (9) SCC 1", "SCC", "(2010) 9 SCC 1"),
    ("1991 Supp (1) SCC 148", "SCC", "(1991) Supp (1) SCC 148"),
    ("(2009) 3 SCC (Cri) 371", "SCC", "(2009) 3 SCC 371"),
    ("(2024) SCC OnLine SC 123", "SCC", "2024 SCC OnLine SC 123"),
    ("1953 Cri LJ 129", "Cri LJ", "1953 Cri LJ 129"),
    ("(1977) Cr.L.J. 950", "Cri LJ", "1977 Cri LJ 950"),
    ("1973 Crl LJ 1686", "Cri LJ", "1973 Cri LJ 1686"),
    ("2005 Cri.LJ 1244", "Cri LJ", "2005 Cri LJ 1244"),
])
def test_other_reporters(text, reporter, normalised):
    c = _one(text)
    assert (c.reporter, c.normalised) == (reporter, normalised)


@pytest.mark.parametrize("text", [
    "Section 302 of the Indian Penal Code, 1860 and s. 34 read with s. 149.",
    "convicted under ss. 302/34 IPC in 1983 and sentenced; see para 12 and para 690.",
    "On 12-03-1983, 2 witnesses were examined at 690 Main Road.",
    "paras 8-9 and 10 of the judgment dated 1983 (2 witnesses).",
    "SUPREME COURT REPORTS [1990] 1 S.C.R.",  # a page header with no page number
    "Cr.P.C. 1973, Section 482 and Crl. A. No. 12 of 1983.",
    "1983 SCC 12",  # no volume and no brackets: too loose
    "the S.C. held in 1983 that 2 SCR-like words are not citations",
])
def test_no_false_hits(text):
    assert pl.parse_citations(text) == []


def test_pinpoint_is_not_the_next_citation():
    found = pl.parse_citations("[1983] 2 SCR 690, 1983 Cri LJ 129 and [1976] 3 SCR 651, (1976) 2 SCC 1")
    assert [(c.reporter, c.normalised, c.pinpoint) for c in found] == [
        ("SCR", "[1983] 2 S.C.R. 690", None), ("Cri LJ", "1983 Cri LJ 129", None),
        ("SCR", "[1976] 3 S.C.R. 651", None), ("SCC", "(1976) 2 SCC 1", None)]


def test_parallel_groups():
    text = "AIR 1965 SC 202 = 1964 (8) SCR 133; AIR 1950 SC 169 and [2002] 1 SCR 1152 : (2002) 3 SCC 327"
    groups = pl.parallel_groups(text, pl.parse_citations(text))
    assert [[c.normalised for c in g] for g in groups] == [
        ["AIR 1965 SC 202", "[1964] 8 S.C.R. 133"], ["AIR 1950 SC 169"],
        ["[2002] 1 S.C.R. 1152", "(2002) 3 SCC 327"]]


def test_may_have_other_report_is_a_superset_of_the_reader():
    assert pl.may_have_other_report("Appeal dismissed.\nM.N. DAMANI\nv.\nS.K. SINHA\n")
    assert pl.may_have_other_report("A  v.  B\n")  # margin letters around the line
    assert not pl.may_have_other_report("Ram v. State of Punjab, decided in 1983, is cited here.\n")


# --- matching ----------------------------------------------------------------------------------


def _target(doc_id, citation, other_page=None, other=False):
    return pl.target_of({"doc_id": doc_id, "citation": citation}, other_page, other)


MATCHER = pl.Matcher([
    _target("1983_2_680_690", "[1983] 2 S.C.R. 680"),
    _target("1983_2_690_700", "[1983] 2 S.C.R. 690"),  # starts on the page the one before ends
    _target("1953_1_80_120", "[1953] 1 S.C.R. 80"),
    _target("1953_2_90_95", "[1953] 2 S.C.R. 90"),
    _target("S_1997_4_276_296", "[1997] SUPP. 4 S.C.R. 276"),
    _target("2001_3_409_423", "[2001] 3 S.C.R. 409", None, True),  # another report, its page unknown
    _target("1960_3_427_431", "[1960] 3 S.C.R. 427", 430, True),  # another report from p. 430
])


def _match(text):
    target = MATCHER.match(_one(text))
    return target.doc_id if target else None


def test_start_page():
    assert _match("[1983] 2 S.C.R. 680") == "1983_2_680_690"
    assert _match("[1983] 2 S.C.R. 690") == "1983_2_690_700"  # a start page wins over the end page


def test_pinpoint_strictly_inside_the_range():
    assert _match("[1983] 2 S.C.R. 685") == "1983_2_680_690"
    assert _match("[1983] 2 S.C.R. 699") == "1983_2_690_700"
    assert _match("[1983] 2 S.C.R. 700") is None  # the end page alone may be the next judgment's start
    assert _match("[1983] 2 S.C.R. 679") is None


def test_explicit_pinpoint_after_a_start_page_may_use_the_full_range():
    c = _one("[1983] 2 S.C.R. 680, 690")
    assert c.pinpoint == 690 and MATCHER.match(c).doc_id == "1983_2_680_690"  # not 1983_2_690_700
    c = _one("[1983] 2 S.C.R. 690 at p. 700")
    assert c.pinpoint == 700 and MATCHER.match(c).doc_id == "1983_2_690_700"


def test_year_supp_and_volume_must_agree():
    assert _match("[1984] 2 S.C.R. 680") is None
    assert _match("[1983] 3 S.C.R. 680") is None
    assert _match("[1997] 4 S.C.R. 276") is None  # not the Supp volume
    assert _match("[1997] Supp. 4 S.C.R. 276") == "S_1997_4_276_296"


def test_no_volume_needs_a_unique_match():
    assert _match("[1953] S.C.R. 80") == "1953_1_80_120"
    assert _match("[1953] S.C.R. 92") is None  # inside both 1953 records: ambiguous


def test_contaminated_records_as_targets():
    assert _match("[2001] 3 S.C.R. 409") == "2001_3_409_423"
    assert _match("[2001] 3 S.C.R. 415") is None  # where the other report starts is unknown
    assert _match("[1960] 3 S.C.R. 429") == "1960_3_427_431"
    assert _match("[1960] 3 S.C.R. 430") is None  # the other report's page


def test_own_citation():
    assert MATCHER.is_own(_one("[1983] 2 S.C.R. 684"), "1983_2_680_690")
    assert MATCHER.is_own(_one("[1983] 2 S.C.R. 690"), "1983_2_680_690")  # its own last page, too
    assert not MATCHER.is_own(_one("[1983] 2 S.C.R. 690"), "1953_1_80_120")


def test_year_mismatch_is_counted_not_fixed():
    c = _one("[1982] 2 S.C.R. 680")
    assert MATCHER.match(c) is None and MATCHER.same_start_other_year(c)


# --- the corpus fixture ------------------------------------------------------------------------

BODY = "The learned counsel for the appellant was heard at length on the\nfacts of the case and the evidence on record before us.\n"


def _numbered(paragraphs):
    return "JUDGMENT\n" + "".join(f"{n}. {text}\n{BODY}" for n, text in enumerate(paragraphs, start=1))


A_TEXT = _numbered([
    "The appeal raises the right of private defence.",
    "This Court held in Kishore v. State, [1976] 3 S.C.R. 651, that the right is limited.",
    "See also (1976) 3 SCR 655 on the same point, and AIR 1957 SC 366 : 1957 Cri LJ 567.",
    "As held in [1983] 2 S.C.R. 684 above, and in (2002) 3 SCC 327.\n684 SUPREME COURT REPORTS [1983] 2 S.C.R.",
    "Nor is [1976] 3 S.C.R. 660 of help: it is the next case in that volume.",
])
B_TEXT = _numbered(["The appellant was convicted under Section 302.", "The appeal is dismissed."])
C_TEXT = _numbered([
    "The appellant relies on [1983] 2 S.C.R. 680, 690.",
    "The same decision, [1983] 2 S.C.R. 685 at p. 688, is binding. Also [2001] 3 S.C.R. 415.",
    "And see [2001] 3 S.C.R. 409 : (2001) 4 SCC 1.",
])
D_TEXT = (_numbered(["The respondent cites [1976] 3 S.C.R. 651 for the test.", "We agree.", "Appeal allowed."])
          + "B.K.M Appeal dismissed.\nM.N. DAMANI\nv.\nS.K. SINHA AND ORS.\nMAY 2, 2001\n"
          + "[D.P. MOHAPATRA AND SHIVARAJ V. PATIL, JJ.]\nCode of Criminal Procedure, 1973-Section 482.\n"
          + "In [1983] 2 S.C.R. 680 this Court held otherwise. See AIR 1999 SC 1.\n")

JUDGMENTS = [
    ("1983_2_680_690", "ANIL versus STATE OF BIHAR", "[1983] 2 S.C.R. 680", "12-04-1983", A_TEXT),
    ("1976_3_651_660", "KISHORE versus STATE", "[1976] 3 S.C.R. 651", "01-03-1976", B_TEXT),
    ("1983_2_690_700", "CHANDER versus STATE OF HARYANA", "[1983] 2 S.C.R. 690", "20-04-1983", C_TEXT),
    ("2001_3_409_423", "RAJU versus STATE OF HARYANA", "[2001] 3 S.C.R. 409", "02-05-2001", D_TEXT),
]


def _record(doc_id, title, citation, date, text):
    return {"doc_id": doc_id, "case_name": f"{title} {citation}", "citation": citation, "title": title,
            "year": int(doc_id[:4]), "decision_date": date, "court": "Supreme Court of India",
            "headnote": f"Headnote of {title}. Cited: [1953] 1 S.C.R. 80.", "full_text": text,
            "ipc_sections": ["302"], "bns_sections": [], "groups": [], "type": "in_scope", "tier": 1}


def _clear():
    for cached in (documents._load_judgments_index_for, jr._parsed, jr._chunk_texts, jr._other_report_from):
        cached.cache_clear()
    jr._in_other_report.clear()
    pl.clear_cache()


@pytest.fixture()
def corpus(tmp_path, monkeypatch):
    records = [_record(*j) for j in JUDGMENTS]
    (tmp_path / "judgments.jsonl").write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")
    (tmp_path / "chunks.jsonl").write_text("", encoding="utf-8")
    paths = dataclasses.replace(config.corpus_paths("v2", "exclude"), judgments=tmp_path / "judgments.jsonl",
                                chunks=tmp_path / "chunks.jsonl")
    monkeypatch.setattr(config, "corpus_paths", lambda *a, **k: paths)
    _clear()
    yield tmp_path
    _clear()


@pytest.fixture(autouse=True)
def no_gemini(monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("Gemini must not be called by precedent links")

    for module, name in ((gemini, "generate_text"), (gemini, "cached_generate"), (gemini, "request"),
                         (qa, "_gemini_generate"), (qa, "_call_gemini_with_retry"), (documents, "summarize_case")):
        monkeypatch.setattr(module, name, boom)


def _keys(entry):
    return [p["key"] for p in entry["paragraphs"]]


def test_cites_counts_each_judgment_once_with_its_paragraphs(corpus):
    links = pl.links_payload("1983_2_680_690")
    assert [(e["doc_id"], _keys(e)) for e in links["cites"]["in_corpus"]] == [("1976_3_651_660", ["para-2", "para-3"])]
    entry = links["cites"]["in_corpus"][0]
    assert (entry["citation"], entry["title"], entry["year"]) == ("[1976] 3 S.C.R. 651", "KISHORE versus STATE", 1976)
    assert entry["paragraphs"][0] == {"key": "para-2", "label": "para 2"}


def test_outside_list_merges_parallels_and_leaves_out_own_and_end_page(corpus):
    outside = pl.links_payload("1983_2_680_690")["cites"]["outside"]
    assert [(o["citation"], o["parallel"], o["reporter"], _keys(o)) for o in outside] == [
        ("AIR 1957 SC 366", ["1957 Cri LJ 567"], "AIR", ["para-3"]),
        ("(2002) 3 SCC 327", [], "SCC", ["para-4"]),
        ("[1976] 3 S.C.R. 660", [], "SCR", ["para-5"]),  # B's last page alone does not link
    ]


def test_start_page_with_pinpoint_and_inside_range(corpus):
    links = pl.links_payload("1983_2_690_700")
    assert [(e["doc_id"], _keys(e)) for e in links["cites"]["in_corpus"]] == [
        ("1983_2_680_690", ["para-1", "para-2"]), ("2001_3_409_423", ["para-3"])]
    outside = [o["citation"] for o in links["cites"]["outside"]]
    assert outside == ["[2001] 3 S.C.R. 415"]  # inside the contaminated record: not linked


def test_contaminated_tail_creates_no_links(corpus):
    links = pl.links_payload("2001_3_409_423")
    assert [e["doc_id"] for e in links["cites"]["in_corpus"]] == ["1976_3_651_660"]
    assert links["cites"]["outside"] == []  # AIR 1999 SC 1 is in the other report's text
    assert "2001_3_409_423" not in [e["doc_id"] for e in pl.links_payload("1983_2_680_690")["cited_by"]]


def test_headnote_is_not_scanned(corpus):
    index = pl.get_index()
    assert all("[1953] 1 S.C.R. 80" not in m.outside for ms in index.mentions.values() for m in ms)


def test_cited_by_and_symmetry(corpus):
    cited_by = pl.links_payload("1976_3_651_660")["cited_by"]
    assert [(e["doc_id"], _keys(e)) for e in cited_by] == [
        ("1983_2_680_690", ["para-2", "para-3"]), ("2001_3_409_423", ["para-1"])]
    pairs_cites, pairs_cited_by = set(), set()
    for doc_id, _t, _c, _d, _x in JUDGMENTS:
        links = pl.links_payload(doc_id)
        pairs_cites |= {(doc_id, e["doc_id"], tuple(_keys(e))) for e in links["cites"]["in_corpus"]}
        pairs_cited_by |= {(e["doc_id"], doc_id, tuple(_keys(e))) for e in links["cited_by"]}
        assert links["counts"] == {"cites_in_corpus": len(links["cites"]["in_corpus"]),
                                   "cites_outside": len(links["cites"]["outside"]),
                                   "cited_by": len(links["cited_by"])}
    assert pairs_cites == pairs_cited_by and len(pairs_cites) == 4


def test_unmatched_scr_and_year_mismatch_counts(corpus):
    index = pl.get_index()
    assert (index.unmatched_scr, index.unmatched_same_start_other_year) == (2, 0)


# --- route -------------------------------------------------------------------------------------


@pytest.fixture()
def client(tmp_path, monkeypatch, corpus):
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "users_test.db")
    auth.init_users_db()
    return TestClient(app)


def _headers(client, role):
    password = "a-long-passphrase-1"
    client.post("/auth/signup", json={"username": f"links_{role}", "password": password, "role": role})
    token = client.post("/auth/login", json={"username": f"links_{role}", "password": password}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_route_needs_a_login(client):
    assert client.get("/judgments/1983_2_680_690/links").status_code == 401
    assert client.get("/judgments/1983_2_680_690/links", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_route_unknown_and_bad_doc_id(client):
    headers = _headers(client, "lawyer")
    response = client.get("/judgments/1999_1_1_9/links", headers=headers)
    assert response.status_code == 404 and response.json()["detail"] == documents.NO_SUCH_JUDGMENT
    assert client.get("/judgments/bad-id!/links", headers=headers).status_code == 422
    assert client.get(f"/judgments/{'1' * 65}/links", headers=headers).status_code == 422


@pytest.mark.parametrize("role", ["lawyer", "judge", "student", "public"])
def test_route_known_judgment_every_role(client, role):
    response = client.get("/judgments/1983_2_680_690/links", headers=_headers(client, role))
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"doc_id", "cites", "cited_by", "counts", "source"}
    assert body == pl.links_payload("1983_2_680_690")  # names are hidden for public in the UI, as in the reader
    assert body["counts"] == {"cites_in_corpus": 1, "cites_outside": 3, "cited_by": 1}
    assert [e["doc_id"] for e in body["cited_by"]] == ["1983_2_690_700"]


def test_route_is_404_on_corpus_v1(client, monkeypatch):
    headers = _headers(client, "lawyer")
    paths = dataclasses.replace(config.corpus_paths(), version="v1")
    monkeypatch.setattr(config, "corpus_paths", lambda *a, **k: paths)
    assert client.get("/judgments/1983_2_680_690/links", headers=headers).status_code == 404
