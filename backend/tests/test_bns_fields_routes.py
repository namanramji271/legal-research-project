"""/search bns_equivalents and /ask source_details: new fields added, old fields unchanged.
Retrieval, the badge searches and Gemini are monkeypatched; no index or network."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")

import qa  # noqa: E402
import search  # noqa: E402

ABID = "ABID versus STATE OF U. P. [1990] 1 S.C.R. 12"
KEHAR = "KEHAR SINGH AND ORS versus STATE (DELHI ADMN.) [1988] SUPP. 2 S.C.R. 24"
SEARCH_OLD_KEYS = {"case_name", "court", "year", "ipc_sections", "snippet",
                   "matched_methods", "matched_terms", "relevance_label"}
SOURCE_DETAIL_KEYS = {"case_name", "ipc_sections", "bns_equivalents", "court", "year", "passage", "chunk_id",
                      "from_other_report"}
ASK_OLD_KEYS = {"answer", "verified", "sources_used", "unverified_citations", "cited_via_sources",
                "retrieved_sources", "translations"}


def _case(name: str, sections: list[str]) -> dict:
    return {"case_name": name, "court": "Supreme Court of India", "year": 1990, "ipc_sections": sections,
            "snippet": "private defence", "chunk_text": "private defence of the body", "score": 9.0,
            "chunk_id": f"doc_{name[:4]}_c000"}  # real retriever records carry it (feat/judgment-reader)


@pytest.fixture
def two_cases(monkeypatch: pytest.MonkeyPatch) -> None:
    cases = [_case(ABID, ["302", "300"]), _case(KEHAR, ["97", "511"])]
    monkeypatch.setattr(search, "retrieve_cases", lambda q, n: [dict(c) for c in cases])
    monkeypatch.setattr(search, "bm25_search", lambda q, n_results: [{"case_name": ABID}])
    monkeypatch.setattr(search, "search_judgments", lambda q, n: [{"case_name": ABID}])


def test_search_adds_bns_equivalents_and_keeps_old_fields(two_cases: None) -> None:
    results = search.search(q="private defence", n_results=5, user=None)
    assert isinstance(results, list) and len(results) == 2
    for result in results:
        assert set(result) == SEARCH_OLD_KEYS | {"bns_equivalents", "chunk_id", "from_other_report"}
    first, second = results
    assert (first["chunk_id"], second["chunk_id"]) == ("doc_ABID_c000", "doc_KEHA_c000")
    assert [(e["ipc"], e["bns"], e["changed"]) for e in first["bns_equivalents"]] == [
        ("302", "103(1)", False), ("300", "101", False)]
    assert [(e["ipc"], e["bns"]) for e in second["bns_equivalents"]] == [("97", "35"), ("511", None)]
    assert first["relevance_label"] == "Strong match"


def test_search_fallback_path_also_has_bns_equivalents(two_cases: None, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_args, **_kwargs):
        raise RuntimeError("badge search down")

    monkeypatch.setattr(search, "bm25_search", broken)
    results = search.search(q="private defence", n_results=5, user=None)
    assert all(set(r) == SEARCH_OLD_KEYS | {"bns_equivalents", "chunk_id", "from_other_report"} for r in results)
    assert results[0]["bns_equivalents"][0]["bns"] == "103(1)"


def test_search_with_no_results_is_still_an_empty_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(search, "retrieve_cases", lambda q, n: [])
    assert search.search(q="dgadfad", n_results=5, user=None) == []


def _ask(monkeypatch: pytest.MonkeyPatch, chunks: list[dict], answer: str) -> dict:
    monkeypatch.setattr(qa, "retrieve_cases", lambda query, n_cases: chunks)
    monkeypatch.setattr(qa, "_call_gemini_with_retry", lambda prompt: SimpleNamespace(text=answer))
    return qa.ask_question("When is private defence available?")


def test_ask_adds_source_details_and_keeps_old_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    chunks = [_case(ABID, ["302", "300"]), _case(KEHAR, ["97"])]
    result = _ask(monkeypatch, chunks, f"See {ABID}.")
    assert set(result) == ASK_OLD_KEYS | {"source_details", "answer_source", "echoed_from_question",
                                          "answer_kind", "citation_mentions", "claim_support", "answered_by"}
    assert result["sources_used"] == [ABID] and result["verified"] is True
    assert [(d["case_name"], d["ipc_sections"]) for d in result["source_details"]] == [
        (ABID, ["302", "300"]), (KEHAR, ["97"])]
    assert all(set(d) == SOURCE_DETAIL_KEYS for d in result["source_details"])
    assert [d["chunk_id"] for d in result["source_details"]] == ["doc_ABID_c000", "doc_KEHA_c000"]
    assert [e["bns"] for e in result["source_details"][0]["bns_equivalents"]] == ["103(1)", "101"]
    assert result["source_details"][1]["bns_equivalents"][0]["changed"] is False


def test_ask_with_no_chunks_has_empty_source_details(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _ask(monkeypatch, [], "unused")
    assert result["source_details"] == []
    # This path never had retrieved_sources; its other fields are unchanged.
    assert set(result) == ASK_OLD_KEYS - {"retrieved_sources"} | {"source_details", "echoed_from_question",
                                                                  "answer_kind", "citation_mentions", "claim_support"}


def test_source_details_dedupes_cases_and_handles_missing_sections() -> None:
    details = qa.source_details([_case(ABID, ["302"]), _case(ABID, ["304"]), {"case_name": KEHAR}])
    assert [(d["case_name"], d["ipc_sections"], len(d["bns_equivalents"])) for d in details] == [
        (ABID, ["302"], 1), (KEHAR, [], 0)]
