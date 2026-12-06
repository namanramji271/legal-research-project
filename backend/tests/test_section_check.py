"""Charge-sheet section checker (section_check.py): detection patterns, bare numbers, other Acts,
overlaps, no false hits on years and law-report citations, grouping, offsets and status notes.
Read-only over the committed mapping; no Gemini."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-for-section-check")

import section_check as sc  # noqa: E402


def found(text):
    return [(s["code"], s["act"], s["section"]) for s in sc.check_text(text)["sections"]]


def one(text, code, section):
    return next(s for s in sc.check_text(text)["sections"] if s["code"] == code and s["section"] == section)


# --- every pattern in the brief ---------------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("Section 302 IPC", [("IPC", None, "302")]),
    ("u/s 302/34 IPC", [("IPC", None, "302"), ("IPC", None, "34")]),
    ("U/S 302/34 I.P.C.", [("IPC", None, "302"), ("IPC", None, "34")]),
    ("Ss. 302, 307 and 34 of the IPC", [("IPC", None, "302"), ("IPC", None, "307"), ("IPC", None, "34")]),
    ("BNS s. 103(1)", [("BNS", None, "103(1)")]),
    ("BNS section 41", [("BNS", None, "41")]),
    ("103(1) read with 3(5) BNS", [("BNS", None, "103(1)"), ("BNS", None, "3(5)")]),
    ("Section 302 r/w 34 IPC", [("IPC", None, "302"), ("IPC", None, "34")]),
    ("s. 101 of the Bharatiya Nyaya Sanhita, 2023", [("BNS", None, "101")]),
    ("Section 302 of the Indian Penal Code, 1860", [("IPC", None, "302")]),
    ("Sections 498-A and 304B IPC", [("IPC", None, "498A"), ("IPC", None, "304B")]),
    ("Sections 34 to 36 BNS", [("BNS", None, "34"), ("BNS", None, "35"), ("BNS", None, "36")]),
])
def test_patterns(text, expected):
    assert found(text) == expected


@pytest.mark.parametrize("text, snippet", [
    ("Section 304A IPC.", "Section 304A IPC"),
    ("He was charged u/s 302 I.P.C.", "u/s 302 I.P.C."),
    ("u/s 302 I. P. C. was framed", "u/s 302 I. P. C."),
    ("Filed under 103(1) BNS.", "103(1) BNS"),
    ("Charged under B.N.S. s. 104.", "B.N.S. s. 104"),
    ("Section 302 of the Indian Penal Code.", "Section 302 of the Indian Penal Code"),
    ("s. 101 of the Bharatiya Nyaya Sanhita, 2023.", "s. 101 of the Bharatiya Nyaya Sanhita, 2023"),
    ("Section 482 CrPC.", "Section 482 CrPC"),
    ("Section 482 Cr.P.C.", "Section 482 Cr.P.C."),
])
def test_a_sentence_full_stop_is_never_taken(text, snippet):
    [ref] = sc.check_text(text)["references"]
    assert ref["snippet"] == snippet
    assert text[ref["offset"]:ref["offset"] + ref["length"]] == ref["snippet"]


def test_dotted_bnss_is_still_not_bns():
    assert found("Section 35 B.N.S.S. and s. 36 B.N.S.S") == [("other", "BNSS", "35"), ("other", "BNSS", "36")]


def test_both_codes_spelled_out_in_one_sentence():
    text = ("Section 302 of the Indian Penal Code, 1860 corresponds to Section 103(1) of the "
            "Bharatiya Nyaya Sanhita, 2023.")
    assert found(text) == [("IPC", None, "302"), ("BNS", None, "103(1)")]


def test_mapping_both_ways():
    assert [m["section"] for m in one("Section 302 IPC", "IPC", "302")["mapped"]] == ["103(1)"]
    assert [m["section"] for m in one("BNS 103(1)", "BNS", "103(1)")["mapped"]] == ["302"]
    plain = one("BNS 103", "BNS", "103")
    assert plain["read_as"] == "103(1)" and plain["mapped"][0]["section"] == "302"
    assert one("Section 307 IPC", "IPC", "307")["in_table"] is False


# --- bare numbers and other Acts --------------------------------------------------------------

@pytest.mark.parametrize("text", ["Section 302", "u/s 302", "Sec. 302 was invoked"])
def test_bare_number_is_code_not_stated_with_both_meanings(text):
    [result] = sc.check_text(text)["sections"]
    assert (result["code"], result["section"]) == ("unstated", "302")
    assert [m["code"] for m in result["meanings"]] == ["IPC", "BNS"]
    ipc, bns = result["meanings"]
    assert ipc["mapped"][0]["section"] == "103(1)"
    assert bns["title"] and bns["title"] != ipc["title"]  # BNS 302 is a different offence
    assert "mapped" not in result  # never guessed


@pytest.mark.parametrize("text, act, section", [
    ("Section 187 BNSS", "BNSS", "187"),
    ("s. 35(3) of the Bharatiya Nagarik Suraksha Sanhita, 2023", "BNSS", "35(3)"),
    ("Section 482 Cr.P.C.", "CrPC", "482"),
    ("u/s 161 CrPC", "CrPC", "161"),
    ("Section 20 of the NDPS Act", "NDPS Act", "20"),
    ("Section 25 of the Arms Act, 1959", "Arms Act", "25"),
    ("Section 63 BSA", "BSA", "63"),
])
def test_other_acts_are_listed_not_mapped(text, act, section):
    [result] = sc.check_text(text)["sections"]
    assert (result["code"], result["act"], result["section"]) == ("other", act, section)
    assert result["note"] == "other Act, not mapped" and "mapped" not in result


def test_bnss_is_not_read_as_bns():
    assert all(code != "BNS" for code, _a, _s in found("Section 187 BNSS and B.N.S.S. s. 35"))


def test_crpc_is_not_read_as_ipc():
    assert all(code != "IPC" for code, _a, _s in found("Section 482 Cr.P.C. and 161 CrPC; Code of Criminal Procedure"))


def test_a_number_before_another_act_ends_the_code_list():
    assert found("IPC 302 and 25 Arms Act") == [("IPC", None, "302"), ("other", "Arms Act", "25")]


# --- no false hits --------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "The incident occurred on 12/03/2024 at 2024 hours.",
    "Mithu v. State of Punjab [1983] 2 S.C.R. 690",
    "AIR 1983 SC 473; (1983) 2 SCC 277; 1983 Cri LJ 811",
    "FIR No. 123/2024 of PS Kotwali, 45 persons present",
    "IPC and BNS are two codes.",
])
def test_no_false_hits(text):
    assert found(text) == []


def test_exception_number_is_not_a_range():
    assert found("Exception 2 to Section 300 IPC") == [("IPC", None, "300")]


def test_years_inside_an_fir_line_are_skipped():
    text = "FIR No. 123/2024 dated 12/03/2024 u/s 302, 307 IPC r/w 34 IPC"
    assert found(text) == [("IPC", None, "302"), ("IPC", None, "307"), ("IPC", None, "34")]


# --- offsets, overlaps, grouping, order -------------------------------------------------------

SAMPLE = ("FIR No. 45/2024. Case registered u/s 302/34 IPC. Later the charge sheet was filed under "
          "Section 103(1) read with 3(5) BNS. The IO also added Section 25 of the Arms Act and "
          "Section 302. Accused remanded u/s 302 IPC.")


def test_offsets_and_snippets_are_exact():
    result = sc.check_text(SAMPLE)
    for ref in result["references"]:
        assert SAMPLE[ref["offset"]:ref["offset"] + ref["length"]] == ref["snippet"]
    for section in result["sections"]:
        for m in section["mentions"]:
            assert SAMPLE[m["offset"]:m["offset"] + len(m["snippet"])] == m["snippet"]
            assert SAMPLE[m["start"]:m["end"]] == m["number"]


def test_overlap_302_34_gives_two_sections_from_one_reference():
    result = sc.check_text("u/s 302/34 IPC")
    [ref] = result["references"]
    assert ref["snippet"] == "u/s 302/34 IPC" and ref["sections"] == [0, 1]
    assert [s["mentions"][0]["number"] for s in result["sections"]] == ["302", "34"]


def test_duplicates_grouped_in_document_order():
    result = sc.check_text(SAMPLE)
    keys = [(s["code"], s["section"]) for s in result["sections"]]
    assert keys == [("IPC", "302"), ("IPC", "34"), ("BNS", "103(1)"), ("BNS", "3(5)"),
                    ("other", "25"), ("unstated", "302")]
    ipc302 = result["sections"][0]
    assert ipc302["count"] == 2 and ipc302["mentions"][0]["offset"] < ipc302["mentions"][1]["offset"]
    offsets = [r["offset"] for r in result["references"]]
    assert offsets == sorted(offsets)
    assert result["summary"]["mentions"] == sum(s["count"] for s in result["sections"])


def test_references_never_overlap():
    refs = sc.check_text(SAMPLE)["references"]
    for a, b in zip(refs, refs[1:]):
        assert a["offset"] + a["length"] <= b["offset"]


# --- collisions and legal-status notes ---------------------------------------------------------

def test_collision_flag():
    assert one("Section 302 IPC", "IPC", "302")["collision"]["number"] == "302"
    assert one("BNS 302", "BNS", "302")["collision"]["number"] == "302"
    assert one("Section 307 IPC", "IPC", "307")["collision"] is None


def test_ipc_303_mithu_note():
    assert "Mithu" in one("Section 303 IPC", "IPC", "303")["status_note"]


def test_only_bns_106_2_is_not_in_force():
    ipc304a = one("Section 304A IPC", "IPC", "304A")
    assert ipc304a["mapped"][0]["section"] == "106(1)"
    assert "106(2)" in ipc304a["status_note"] and "106(1), which is in force" in ipc304a["status_note"]
    assert one("BNS 106(2)", "BNS", "106(2)")["status_note"].startswith("Not in force")
    assert "Sub-section (2)" in one("BNS 106", "BNS", "106")["status_note"]
    assert one("BNS 106(1)", "BNS", "106(1)")["status_note"] is None
    assert one("Section 302 IPC", "IPC", "302")["status_note"] is None


def test_has_detail_follows_the_detail_route():
    assert one("Section 302 IPC", "IPC", "302")["has_detail"] is True
    assert one("Section 307 IPC", "IPC", "307")["has_detail"] is False
