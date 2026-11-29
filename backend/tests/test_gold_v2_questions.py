"""eval/gold_v2_questions.py: the frozen question file passes every rule; each kind of break is caught."""

from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from eval import gold_v2_questions as gq  # noqa: E402


@pytest.fixture(scope="module")
def frozen() -> dict:
    return gq.load()


def edited(doc: dict, need_id: str, **changes) -> dict:
    doc = copy.deepcopy(doc)
    need = gq.needs_by_id(doc)[need_id]
    for key, value in changes.items():
        need[key] = value
    return doc


def test_frozen_file_is_valid(frozen: dict) -> None:
    assert gq.problems(frozen) == []
    assert frozen["status"] == "FROZEN" and len(frozen["needs"]) == 30


def test_split_is_the_seeded_stratified_draw(frozen: dict) -> None:
    assert gq.seeded_split(frozen["needs"]) == ["C01", "G01", "G10", "H07", "M03", "PD03"] == frozen["split"]["dev"]
    assert len(frozen["split"]["test"]) == 24 and not set(frozen["split"]["test"]) & set(frozen["split"]["dev"])
    shuffled = list(reversed(frozen["needs"]))
    assert gq.seeded_split(shuffled) == frozen["split"]["dev"]  # independent of file order
    per_family = {f: sum(gq.needs_by_id(frozen)[i]["family"] == f for i in frozen["split"]["dev"])
                  for f in gq.FAMILY_ORDER}
    assert per_family == gq.DEV_PER_FAMILY


def test_ipc_and_bns_differ_only_in_citations(frozen: dict) -> None:
    for need in frozen["needs"]:
        if need["id"] in gq.NO_TEMPLATE:
            continue
        masked = {code: need["phrasings"][code] for code in ("ipc", "bns")}
        for code in masked:
            for cite in need["citations"][code]:
                masked[code] = masked[code].replace(cite, "<C>")
        assert masked["ipc"] == masked["bns"], need["id"]


def test_mapping_includes_csv_rows_and_confirmed_extras() -> None:
    mapping = gq.ipc_to_bns()
    assert mapping["302"] == "103(1)" and mapping["99"] == "37" and mapping["304"] == "105"
    assert mapping["34"] == "3(5)" and mapping["149"] == "190"


@pytest.mark.parametrize(("ipc", "bns"), [
    ("Section 99 IPC", "Section 37 BNS"),
    ("Sections 96 to 102 IPC", "Sections 34 to 40 BNS"),
    ("Exception 2 to Section 300 IPC", "Exception 2 to Section 101 BNS"),
    ("clause Thirdly of Section 300 IPC", "clause (c) of Section 101 BNS"),
    ("Explanation 2 to Section 299 IPC", "Explanation 2 to Section 100 BNS"),
    ("Part I from Part II of Section 304 IPC", "the first part from the second part of Section 105 BNS"),
    ("Section 302 read with Section 34 IPC", "Section 103(1) read with Section 3(5) BNS"),
    ("Section 32(1) of the Evidence Act", "Section 26(a) BSA"),
    ("Section 27 of the Evidence Act", "the proviso to Section 23 BSA"),
])
def test_citation_pairs_that_map(ipc: str, bns: str) -> None:
    assert gq.citation_pair_problem(ipc, bns, gq.ipc_to_bns()) is None


@pytest.mark.parametrize(("ipc", "bns", "why"), [
    ("Section 99 IPC", "Section 38 BNS", "does not map"),
    ("Section 302 IPC", "Section 103 BNS", "does not map"),
    ("Exception 2 to Section 300 IPC", "Exception 4 to Section 101 BNS", "Exception numbers differ"),
    ("clause Thirdly of Section 300 IPC", "clause (d) of Section 101 BNS", "clause Thirdly"),
    ("Section 27 of the Evidence Act", "Section 23 BSA", "proviso"),
    ("Section 32 of the Evidence Act", "Section 26 BSA", "does not map"),
    ("Section 302 IPC", "Section 26 BSA", "codes do not correspond"),
    ("Part I from Part II of Section 304 IPC", "Section 105 BNS", "Part I/II"),
])
def test_citation_pairs_that_do_not_map(ipc: str, bns: str, why: str) -> None:
    assert why in gq.citation_pair_problem(ipc, bns, gq.ipc_to_bns())


def test_broken_files_are_rejected(frozen: dict) -> None:
    pd01 = gq.needs_by_id(frozen)["PD01"]
    cases = {
        "digit": edited(frozen, "G01", phrasings={**gq.needs_by_id(frozen)["G01"]["phrasings"],
                                                  "plain": "Under section 302, when can..."}),
        "BNS in IPC": edited(frozen, "G01", phrasings={**gq.needs_by_id(frozen)["G01"]["phrasings"],
                                                       "ipc": "Murder under Section 103(1) BNS?"}),
        "template": edited(frozen, "PD01", phrasings={**pd01["phrasings"], "bns": pd01["phrasings"]["bns"] + " "}),
        "unmapped": edited(frozen, "PD01", citations={"ipc": pd01["citations"]["ipc"],
                                                      "bns": ["Section 38 BNS", "Exception 2 to Section 101 BNS"]}),
        "relevance": edited(frozen, "PD01", relevance={"2": "x", "1": ""}),
        "split": edited(frozen, "PD01", split="dev"),
    }
    expected = {"digit": "plain phrasing contains a digit", "BNS in IPC": "IPC phrasing cites BNS",
                "template": "not the template rendered", "unmapped": "does not map",
                "relevance": "relevance needs", "split": "split field"}
    for name, doc in cases.items():
        with pytest.raises(gq.QuestionsError, match=expected[name]):
            gq.validate(doc)
    duplicate = copy.deepcopy(frozen)
    duplicate["needs"][1]["id"] = duplicate["needs"][0]["id"]
    assert any("unique need ids" in p for p in gq.problems(duplicate))
    s01 = edited(frozen, "S01", template="{0}")
    assert any("S01: must have no template" in p for p in gq.problems(s01))
