"""query_translation.py and its wiring into /search, /translate and /ask. No Gemini calls."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")

import config  # noqa: E402
import mapping  # noqa: E402
import qa  # noqa: E402
import query_translation as qt  # noqa: E402
import search  # noqa: E402
from eval import gold_v2_questions as gq  # noqa: E402


def tr(text: str) -> tuple[str, list[dict]]:
    return qt.translate_query(text, enabled=True)


# --- detection and replacement -------------------------------------------------------------------

@pytest.mark.parametrize("query, expected", [
    ("punishment under Section 103 BNS", "punishment under Section 302 IPC"),
    ("punishment under BNS 103(1)", "punishment under IPC 302"),
    ("murder under s. 101 of the Bharatiya Nyaya Sanhita", "murder under s. 300 of the IPC"),
    ("murder under s. 101 of the Bharatiya Nyaya Sanhita, 2023", "murder under s. 300 of the IPC"),
    ("private defence under BNS section 41", "private defence under IPC section 103"),
    ("Sections 100 and 101 BNS", "Sections 299 and 300 IPC"),
    ("conviction under 103(1) BNS", "conviction under 302 IPC"),
    ("Section 103 of BNS", "Section 302 of IPC"),
    ("BNS Sections 100 and 101", "IPC Sections 299 and 300"),
    ("B.N.S. s. 104", "IPC s. 303"),
    ("Sections 34 to 40 BNS", "Sections 96 to 102 IPC"),
    ("Sections 41 to 43 BNS", "Sections 103 to 105 IPC"),
    ("Section 103(1) read with Section 3(5) BNS", "Section 302 read with Section 34 IPC"),
    ("Section 103(1) read with Section 190 BNS", "Section 302 read with Section 149 IPC"),
    ("Exception 2 to Section 101 BNS", "Exception 2 to Section 300 IPC"),
    ("clause (c) of Section 101 BNS", "clause (c) of Section 300 IPC"),
    ("death by negligence, section 106 bns", "death by negligence, section 304A IPC"),
])
def test_explicit_bns_references_are_replaced(query: str, expected: str) -> None:
    retrieval_query, translations = tr(query)
    assert retrieval_query == expected
    assert translations and all(t["ipc"] for t in translations)


def test_replacement_removes_the_colliding_bns_number() -> None:
    retrieval_query, translations = tr("When is it murder under Section 101 BNS?")
    assert "101" not in retrieval_query and "BNS" not in retrieval_query
    assert translations == [{"bns": "101", "ipc": "300", "title": "Murder (definition)",
                             "note": translations[0]["note"]}]


def test_plain_number_maps_through_subsection_1() -> None:
    _q, translations = tr("Section 103 BNS")
    assert translations[0]["bns"] == "103(1)" and translations[0]["ipc"] == "302"
    assert translations[0]["title"] == "Punishment for murder"
    assert translations[0]["note"].startswith("BNS 103 read as BNS 103(1).")


@pytest.mark.parametrize("query", [
    "Section 103",                    # bare number: ambiguous
    "Section 302 IPC",                # already IPC
    "Sections 96 to 106 IPC",
    "the proviso to Section 23 BSA",  # BSA is not translated
    "a dying declaration",
    "In 2023 BNS replaced the IPC",   # a year, not a section
    "Exception 4 to Section 300",
])
def test_bare_numbers_ipc_and_other_text_unchanged(query: str) -> None:
    assert tr(query) == (query, [])


def test_mixed_ipc_and_bns_query() -> None:
    retrieval_query, translations = tr("Section 302 IPC and Section 101 BNS, Section 105 IPC")
    assert retrieval_query == "Section 302 IPC and Section 300 IPC, Section 105 IPC"
    assert [(t["bns"], t["ipc"]) for t in translations] == [("101", "300")]


def test_unmapped_section_stays_bns_and_is_reported() -> None:
    retrieval_query, translations = tr("mob lynching under Section 103(2) BNS")
    assert retrieval_query == "mob lynching under Section 103(2) BNS"
    assert translations == [{"bns": "103(2)", "ipc": None, "title": None, "note": qt.UNMAPPED_NOTE}]


def test_mixed_mapped_and_unmapped_keeps_unmapped_labelled_bns() -> None:
    retrieval_query, translations = tr("Sections 103(2) and 101 BNS")
    assert retrieval_query == "Section 300 IPC and Section 103(2) BNS"
    assert {(t["bns"], t["ipc"]) for t in translations} == {("103(2)", None), ("101", "300")}


def test_translation_off_leaves_query_untouched(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "SETTINGS", config.load_settings({"QUERY_TRANSLATION": "off"}))
    assert qt.translate_query("Section 103(1) BNS") == ("Section 103(1) BNS", [])
    monkeypatch.setattr(config, "SETTINGS", config.load_settings({}))
    assert qt.translate_query("Section 103(1) BNS")[0] == "Section 302 IPC"


def test_query_translation_setting() -> None:
    assert config.load_settings({}).query_translation is True
    for value, expected in (("on", True), ("TRUE", True), ("1", True), ("off", False), ("no", False)):
        assert config.load_settings({"QUERY_TRANSLATION": value}).query_translation is expected
    with pytest.raises(ValueError, match="QUERY_TRANSLATION must be one of"):
        config.load_settings({"QUERY_TRANSLATION": "maybe"})


def test_all_gold_v2_bns_phrasings_lose_every_bns_reference() -> None:
    doc = gq.load()
    for need in doc["needs"]:
        retrieval_query, translations = tr(need["phrasings"]["bns"])
        assert not re.search(r"BNS|Nyaya", retrieval_query), need["id"]
        assert translations and all(t["ipc"] for t in translations), need["id"]


# --- the confirmed extras moved out of eval code -------------------------------------------------

def test_confirmed_extras_unchanged_and_shared() -> None:
    assert mapping.CONFIRMED_EXTRA_IPC_BNS == {"34": "3(5)", "149": "190"}
    assert gq.EXTRA_IPC_BNS == mapping.CONFIRMED_EXTRA_IPC_BNS
    rows = {r["bns_section"]: r["ipc_section"] for r in mapping.load_mapping_rows()}
    assert rows["3(5)"] == "34" and rows["190"] == "149" and rows["103(1)"] == "302"
    assert len(rows) == 20  # 18 CSV rows (unchanged) + 2 confirmed extras


def test_mapping_csv_unchanged() -> None:
    """The CSV content is unchanged, whatever line endings the checkout uses.

    gold_spec_v2.md section 3 froze SHA-256 35578bbc... of a Windows working copy (CRLF). Git stores
    the file with LF (.gitattributes eol=lf), so a Linux CI checkout hashes to 7fc31f5b...; both are
    the same content. Compare on LF-normalised bytes, and check that their CRLF form is the frozen hash.
    """
    import hashlib
    lf = mapping.CSV_PATH.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(lf).hexdigest() == "7fc31f5bf6f4887c496ba5aa58ff8a2fd686af56626b930bc1ebff832a42bea4"
    assert hashlib.sha256(lf.replace(b"\n", b"\r\n")).hexdigest() == (
        "35578bbca36169bd4a2777fd644144e2fd4807bdc9b18c43f4f7d392bfd2ca74")


# --- /search and /translate ----------------------------------------------------------------------

def test_search_retrieves_with_the_translated_query(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = {}

    def fake_retrieve(query: str, n_cases: int) -> list:
        seen["query"] = query
        return []

    monkeypatch.setattr(search, "retrieve_cases", fake_retrieve)
    assert search.search(q="punishment for murder under Section 103(1) BNS", n_results=5, user=None) == []
    assert seen["query"] == "punishment for murder under Section 302 IPC"


def test_translate_endpoint_returns_query_and_translations() -> None:
    body = search.translate(q="Section 103(1) read with Section 3(5) BNS", user=None)
    assert body["retrieval_query"] == "Section 302 read with Section 34 IPC"
    assert [(t["bns"], t["ipc"]) for t in body["translations"]] == [("103(1)", "302"), ("3(5)", "34")]
    assert json.loads(json.dumps(body)) == body
    assert search.translate(q="Section 302 IPC", user=None) == {"retrieval_query": "Section 302 IPC",
                                                                "translations": []}


def test_translate_route_requires_lawyer_or_judge() -> None:
    route = next(r for r in search.router.routes if getattr(r, "path", "") == "/translate")
    assert [d.call.__qualname__ for d in route.dependant.dependencies] == ["require_role.<locals>._check"]


# --- /ask -----------------------------------------------------------------------------------------

CHUNK = {"case_name": "ABID versus STATE OF U. P. [1990] 1 S.C.R. 12", "court": "Supreme Court of India",
         "year": 1990, "ipc_sections": ["302"], "chunk_text": "body"}


def _ask(monkeypatch: pytest.MonkeyPatch, question: str, history=None) -> tuple[dict, dict]:
    seen = {}
    monkeypatch.setattr(qa, "retrieve_cases", lambda query, n_cases: seen.setdefault("query", query) and [CHUNK])

    def fake_gemini(prompt: str):
        seen["prompt"] = prompt
        return SimpleNamespace(text="An answer.")

    monkeypatch.setattr(qa, "_call_gemini_with_retry", fake_gemini)
    return qa.ask_question(question, conversation_history=history), seen


def test_ask_retrieves_translated_but_sends_users_question_with_note(monkeypatch: pytest.MonkeyPatch) -> None:
    result, seen = _ask(monkeypatch, "What is the punishment under Section 103(1) BNS?")
    assert seen["query"] == "What is the punishment under Section 302 IPC?"
    assert "Question: What is the punishment under Section 103(1) BNS?" in seen["prompt"]
    assert "Note: the judgments use IPC numbering; BNS 103(1) corresponds to IPC 302." in seen["prompt"]
    assert [(t["bns"], t["ipc"]) for t in result["translations"]] == [("103(1)", "302")]


def test_ask_without_bns_has_no_note_and_empty_translations(monkeypatch: pytest.MonkeyPatch) -> None:
    result, seen = _ask(monkeypatch, "What is the punishment for murder under Section 302 IPC?")
    assert "Note: the judgments use IPC numbering" not in seen["prompt"]
    assert result["translations"] == []


def test_follow_up_retrieval_query_is_translated(monkeypatch: pytest.MonkeyPatch) -> None:
    history = [qa.ConversationTurn(question="Explain Section 101 BNS", answer="...")]
    result, seen = _ask(monkeypatch, "Give an example.", history)
    assert seen["query"] == "Explain Section 300 IPC Give an example."
    assert [(t["bns"], t["ipc"]) for t in result["translations"]] == [("101", "300")]


def test_prompt_unchanged_without_translation_note() -> None:
    assert qa.build_prompt("q", [CHUNK]) == qa.build_prompt("q", [CHUNK], translation_note="")


def test_prompt_note_lists_mapped_sections_only() -> None:
    _q, translations = tr("Sections 103(2) and 101 BNS")
    assert qt.prompt_note(translations) == "Note: the judgments use IPC numbering; BNS 101 corresponds to IPC 300."
    assert qt.prompt_note([]) == ""
