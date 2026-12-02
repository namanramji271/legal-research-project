"""Phase 3b additions to /ask (additive): answer_kind (D1), citation_mentions, and court /
year / passage in source_details. Retrieval and Gemini are monkeypatched; no index or network."""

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

ABID = "ABID versus STATE OF U. P. [1990] 1 S.C.R. 12"
KEHAR = "KEHAR SINGH AND ORS versus STATE (DELHI ADMN.) [1988] SUPP. 2 S.C.R. 24"
QUOTED = "The court relied on Virsa Singh v. State of Punjab for the test under clause Thirdly."


def _case(name: str, sections: list[str], snippet: str = "private defence", text: str = "") -> dict:
    return {"case_name": name, "court": "Supreme Court of India", "year": 1990, "ipc_sections": sections,
            "snippet": snippet, "chunk_text": text or snippet}


def _ask(monkeypatch: pytest.MonkeyPatch, chunks: list[dict], answer: str, question: str = "When?") -> dict:
    monkeypatch.setattr(qa, "retrieve_cases", lambda query, n_cases: chunks)
    monkeypatch.setattr(qa, "_call_gemini_with_retry", lambda prompt: SimpleNamespace(text=answer))
    return qa.ask_question(question)


@pytest.mark.parametrize("answer", [
    "The provided judgments do not contain information about GST registration.",
    "There is no information about this in the retrieved cases.",
    "I cannot answer this question from the context provided.",
])
def test_decline_is_answer_kind_declined(monkeypatch: pytest.MonkeyPatch, answer: str) -> None:
    assert _ask(monkeypatch, [_case(ABID, ["302"])], answer)["answer_kind"] == "declined"


def test_an_answer_is_answer_kind_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _ask(monkeypatch, [_case(ABID, ["302"])], f"In {ABID} the Court held the act was murder.")
    assert result["answer_kind"] == "answer"
    assert result["verified"] is True  # the checker's outputs are unchanged by answer_kind


def test_nothing_retrieved_is_declined_with_no_mentions(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _ask(monkeypatch, [], "unused")
    assert result["answer_kind"] == "declined"
    assert result["citation_mentions"] == []


def test_citation_mentions_carry_the_checker_outcome(monkeypatch: pytest.MonkeyPatch) -> None:
    answer = ("In Abid v. State of U. P. the Court held so. Virsa Singh v. State of Punjab set the test. "
              "Ram Lal v. State of Bihar is invented. You asked about Mohan v. State of Goa.")
    chunks = [_case(ABID, ["302"]), _case(KEHAR, ["97"], text=QUOTED)]
    result = _ask(monkeypatch, chunks, answer, question="What did Mohan v. State of Goa decide?")
    assert [(m["text"], m["status"], m["case_name"], m["mark"]) for m in result["citation_mentions"]] == [
        # text is the checker's own string; mark drops "In" and the run-on "the Court".
        ("In Abid v. State of U. P. the Court", "source", ABID, "Abid v. State of U. P."),
        ("Virsa Singh v. State of Punjab", "via_sources", None, "Virsa Singh v. State of Punjab"),
        ("Ram Lal v. State of Bihar", "unverified", None, "Ram Lal v. State of Bihar"),
        ("Mohan v. State of Goa.", "echoed", None, "Mohan v. State of Goa."),
    ]
    # The same split as the lists the checker already returns.
    by_status = lambda s: [m["text"] for m in result["citation_mentions"] if m["status"] == s]  # noqa: E731
    assert by_status("unverified") == result["unverified_citations"]
    assert by_status("via_sources") == result["cited_via_sources"]
    assert by_status("echoed") == result["echoed_from_question"]
    assert result["sources_used"] == [ABID]


def test_citation_mentions_name_the_matching_source_by_scr_citation(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _ask(monkeypatch, [_case(ABID, ["302"]), _case(KEHAR, ["97"])],
                  "As held in [1988] Supp. 2 S.C.R. 24, common intention needs a prior meeting of minds.")
    assert result["citation_mentions"] == [{"text": "[1988] Supp. 2 S.C.R. 24", "status": "source",
                                            "case_name": KEHAR, "mark": "[1988] Supp. 2 S.C.R. 24"}]


def test_source_details_add_court_year_and_the_search_snippet(monkeypatch: pytest.MonkeyPatch) -> None:
    long_snippet = "x" * 450
    result = _ask(monkeypatch, [_case(ABID, ["302"], snippet="The accused struck first."),
                                _case(KEHAR, ["97"], snippet=long_snippet)], "Answer.")
    first, second = result["source_details"]
    assert (first["court"], first["year"], first["passage"]) == (
        "Supreme Court of India", 1990, "The accused struck first.")
    assert len(second["passage"]) == qa.PASSAGE_MAX_CHARS
    # Unchanged fields keep their values.
    assert first["case_name"] == ABID and first["ipc_sections"] == ["302"]


def test_source_details_tolerate_missing_court_year_snippet() -> None:
    (detail,) = qa.source_details([{"case_name": ABID}])
    assert (detail["court"], detail["year"], detail["passage"]) == ("", None, "")
