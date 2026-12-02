"""Mapping page: official section texts (reference/section_texts.json and its fetch-script parsers),
word diff, collisions, summaries, cases in this collection and /mapping/detail. No network, no
Gemini, no local-only data (the corpus is a fixture)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi import HTTPException

BACKEND_DIR = Path(__file__).resolve().parents[1]
for path in (BACKEND_DIR, BACKEND_DIR / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import fetch_section_texts as fetch  # noqa: E402
import mapping  # noqa: E402
import mapping_detail  # noqa: E402
import mapping
import section_texts  # noqa: E402

ROWS = mapping.load_mapping_rows()


# --- committed data ---------------------------------------------------------------------------

@pytest.mark.parametrize("row", ROWS, ids=lambda r: f"IPC{r['ipc_section']}")
def test_every_mapped_pair_has_both_official_texts(row):
    ipc, bns = section_texts.get("IPC", row["ipc_section"]), section_texts.get("BNS", row["bns_section"])
    assert ipc and bns
    for entry in (ipc, bns):
        assert entry["text"].strip() and entry["title"].strip()
        assert entry["source_url"].startswith("https://indiacode.gov.in/")
        assert entry["retrieved_on"]
    assert "amended up to 2019" in ipc["source_note"]
    assert "Illustration" not in ipc["text"] and "Illustrations." not in bns["text"]


def test_collision_numbers_have_both_codes_stored():
    for number in ("34", "44", "96", "106", "299", "304"):
        assert section_texts.get("IPC", number) and section_texts.get("BNS", number)


def test_sub_section_extracts_are_marked():
    entry = section_texts.get("BNS", "103(1)")
    assert entry["extract_of"] == "103" and entry["text"].startswith("(1) ")
    assert "(2)" not in entry["text"]


@pytest.mark.parametrize("row", ROWS, ids=lambda r: f"IPC{r['ipc_section']}")
def test_every_pair_has_a_summary_with_its_basis(row):
    summary = mapping_detail._summary(row["ipc_section"])
    assert summary and summary["summary"].strip()
    assert summary["bns"] == row["bns_section"]
    assert summary["based_on"] and set(summary["based_on"]) <= {"csv_note", "confirmed_extra_note",
                                                                "text_comparison"}


# --- diff -------------------------------------------------------------------------------------

def test_word_diff_marks_added_and_removed_words():
    ops = section_texts.word_diff("house-breaking by night continues", "house-breaking after sunset continues")
    assert ops == [{"op": "equal", "text": "house-breaking", "old_text": "house-breaking"},
                   {"op": "removed", "text": "by night"}, {"op": "added", "text": "after sunset"},
                   {"op": "equal", "text": "continues", "old_text": "continues"}]
    assert section_texts.diff_stats(ops) == {"equal": 2, "removed": 2, "added": 2}


def test_word_diff_ignores_amendment_brackets_quotes_and_case():
    ops = section_texts.word_diff("[imprisonment for life], and the child’s", "Imprisonment for life], and the child's")
    assert [op["op"] for op in ops] == ["equal"]


def test_word_diff_keeps_paragraph_breaks():
    ops = section_texts.word_diff("a b\nc", "a b\nc d")
    assert ops[0] == {"op": "equal", "text": "a b\nc", "old_text": "a b\nc"}
    assert ops[-1] == {"op": "added", "text": "d"}


def test_ipc_302_and_bns_103_1_differ_only_in_punctuation_and_the_clause_label():
    # The stored texts: "death, or [imprisonment for life], ... fine." vs "(1) ... death or
    # imprisonment for life, ... fine..". Nothing may read as removed: not "death,", not "fine.".
    ipc, bns = section_texts.get("IPC", "302")["text"], section_texts.get("BNS", "103(1)")["text"]
    ops = section_texts.word_diff(ipc, bns)
    assert {op["op"] for op in ops} == {"label", "equal"}
    assert ops[0] == {"op": "label", "side": "new", "text": "(1)"}
    assert section_texts.diff_stats(ops) == {"equal": 19, "removed": 0, "added": 0}
    # Each side still reads exactly as stored, punctuation and brackets included.
    assert section_texts.side_text(ops, "old") == ipc
    assert section_texts.side_text(ops, "new") == bns


def test_punctuation_alone_is_never_a_change():
    ops = section_texts.word_diff("with death, or fine.", "with death or fine.. —")
    assert [op["op"] for op in ops] == ["equal"]
    assert ops[0]["old_text"] == "with death, or fine." and ops[0]["text"] == "with death or fine.. —"


def test_punctuation_inside_a_word_still_counts():
    ops = section_texts.word_diff("under section 3(4) applies", "under section 3(5) applies")
    assert {"op": "removed", "text": "3(4)"} in ops and {"op": "added", "text": "3(5)"} in ops


def test_a_real_word_change_beside_punctuation_is_still_found():
    ipc, bns = section_texts.get("IPC", "304")["text"], section_texts.get("BNS", "105")["text"]
    stats = section_texts.diff_stats(section_texts.word_diff(ipc, bns))
    assert stats["removed"] > 0 and stats["added"] > 0


def test_a_leading_clause_label_on_both_sides_is_equal_text():
    ops = section_texts.word_diff("(1) Whoever does it", "(1) Whoever does it")
    assert [op["op"] for op in ops] == ["equal"]


def test_every_mapped_pair_rebuilds_both_official_texts():
    for row in mapping.load_mapping_rows():
        ipc, bns = section_texts.get("IPC", row["ipc_section"]), section_texts.get("BNS", row["bns_section"])
        ops = section_texts.word_diff(ipc["text"], bns["text"])
        assert section_texts.side_text(ops, "old") == ipc["text"], row
        assert section_texts.side_text(ops, "new") == bns["text"], row


def test_identical_official_texts_have_no_changes():
    ops = section_texts.word_diff(section_texts.get("IPC", "299")["text"], section_texts.get("BNS", "100")["text"])
    assert [op["op"] for op in ops] == ["equal"]


# --- collisions ---------------------------------------------------------------------------------

def test_collisions_are_computed_from_the_titles():
    collisions = section_texts.collisions()
    assert collisions["100"]["IPC"]["title"].startswith("When the right of private defence")
    assert collisions["100"]["BNS"]["title"] == "Culpable homicide"
    assert collisions["34"]["BNS"]["title"] == "Things done in private defence"
    assert "304A" not in collisions  # BNS has no 304A
    assert section_texts.collision_for("103(1)") == collisions["103"]


def test_same_title_is_not_a_collision():
    assert section_texts._same_meaning("Right of private defence of the body", "Right of private defence of body")
    assert not section_texts._same_meaning("Murder", "Disturbing religious assembly")


# --- cases in this collection -------------------------------------------------------------------

RECORDS = (
    {"case_name": "A v B [1990]", "title": "A versus B", "year": 1990, "decision_date": "01-02-1990",
     "ipc_sections": ["302", "34"]},
    {"case_name": "C v D [1985]", "title": "C versus D", "year": 1985, "decision_date": "05-06-1985",
     "ipc_sections": ["302"]},
    {"case_name": "E v F [1999]", "title": "E versus F", "year": 1999, "decision_date": "10-10-1999",
     "ipc_sections": ["302"]},
    {"case_name": "G v H [1999]", "title": "G versus H", "year": 1999, "decision_date": "01-03-1999",
     "ipc_sections": ["302"]},
    {"case_name": "I v J [2001]", "title": "I versus J", "year": 2001, "decision_date": None,
     "ipc_sections": ["300"]},
)


def test_cases_fewest_sections_first_then_most_recent():
    cases = mapping_detail.cases_for_ipc("302", RECORDS)
    assert cases["count"] == 4 and cases["corpus_size"] == 5
    assert cases["year_range"] == [1985, 1999]
    assert [c["case_name"] for c in cases["top"]] == ["E v F [1999]", "G v H [1999]", "C v D [1985]", "A v B [1990]"]
    assert cases["top"][0]["search_query"] == "E versus F section 302 IPC"
    assert "fewest IPC sections" in cases["order_rule"]


def test_cases_none_found():
    assert mapping_detail.cases_for_ipc("304A", RECORDS) == {
        "ipc_section": "304A", "count": 0, "corpus_size": 5, "year_range": None, "by_year": [],
        "order_rule": mapping_detail.CASE_ORDER_RULE, "top": []}


def test_cases_by_year_counts_add_up_and_are_sorted():
    cases = mapping_detail.cases_for_ipc("302", RECORDS)
    assert cases["by_year"] == [{"year": 1985, "count": 1}, {"year": 1990, "count": 1}, {"year": 1999, "count": 2}]
    assert sum(y["count"] for y in cases["by_year"]) == cases["count"]
    years = [y["year"] for y in cases["by_year"]]
    assert years == sorted(years)


def test_cases_by_year_leaves_out_judgments_without_a_year():
    records = RECORDS + ({"case_name": "K v L", "title": "K versus L", "year": None, "ipc_sections": ["302"]},)
    cases = mapping_detail.cases_for_ipc("302", records)
    assert cases["count"] == 5 and sum(y["count"] for y in cases["by_year"]) == 4


def test_cases_unavailable_without_corpus(monkeypatch):
    monkeypatch.setattr(mapping_detail, "_corpus_records", lambda: None)
    assert mapping_detail.cases_for_ipc("302") is None


# --- /mapping/detail ----------------------------------------------------------------------------

@pytest.fixture
def corpus(monkeypatch):
    monkeypatch.setattr(mapping_detail, "_corpus_records", lambda: RECORDS)


def test_detail_ipc_302(corpus):
    result = mapping_detail.get_mapping_detail("ipc", "302")
    assert result["mapping"]["bns_section"] == "103(1)"
    assert result["changed"] is False  # the BnsBadges override for 302
    assert result["collision"]["BNS"]["title"].startswith("Uttering words")
    assert result["ipc_text"]["section"] == "302" and result["bns_text"]["section"] == "103(1)"
    assert {op["op"] for op in result["diff"]} <= {"equal", "added", "removed", "label"}
    assert result["summary"]["bns"] == "103(1)"
    assert result["cases"]["count"] == 4
    assert result["not_in_table"] is None


@pytest.mark.parametrize("row", ROWS, ids=lambda r: f"IPC{r['ipc_section']}")
def test_changed_tag_matches_the_badges(corpus, row):
    result = mapping_detail.detail("IPC", row["ipc_section"])
    assert result["changed"] == mapping.bns_equivalents([row["ipc_section"]])[0]["changed"]


def test_detail_bns_plain_number_reads_sub_section_one(corpus):
    result = mapping_detail.detail("BNS", "103")
    assert result["mapping"]["ipc_section"] == "302"
    assert result["collision"]["IPC"]["title"].startswith("When the right of private defence of property")


def test_detail_confirmed_extra(corpus):
    result = mapping_detail.detail("IPC", "34")
    assert result["mapping"]["bns_section"] == "3(5)" and result["mapping"]["confirmed_extra"] is True
    assert result["changed"] is False


def test_detail_unmapped_number_with_collision(corpus):
    result = mapping_detail.detail("BNS", "96")
    assert result["mapping"] is None and "not in this tool's mapping table" in result["not_in_table"]
    assert result["looked_up_text"]["title"] == "Procuration of child"
    assert result["collision"]["IPC"]["title"] == "Things done in private defence"


def test_detail_unknown_section_is_404(corpus):
    with pytest.raises(HTTPException) as error:
        mapping_detail.detail("IPC", "999")
    assert error.value.status_code == 404
    with pytest.raises(HTTPException) as error:
        mapping_detail.detail("CrPC", "1")
    assert error.value.status_code == 400


# --- fetch script parsers (synthetic input) ------------------------------------------------------

HR = '<br/><hr style="border: none;"/> '


def test_bns_html_paragraphs_and_illustrations():
    note = (f'<span></span>Whoever causes death commits culpable homicide.{HR}'
            f'<center style="font-size: 17px;"><i>Illustrations.</center></i>{HR}'
            f'<span></span>(a) A lays sticks over a pit.{HR}<span></span>(b) A knows Z.{HR}'
            f'<span></span>Explanation 1.---A person who causes bodily injury.{HR}')
    text, blocks, doubts = fetch.split_illustrations(fetch.bns_paragraphs(note))
    assert text == ["Whoever causes death commits culpable homicide.",
                    "Explanation 1.—A person who causes bodily injury."]
    assert blocks == [{"after": "Whoever causes death commits culpable homicide.",
                       "items": ["(a) A lays sticks over a pit.", "(b) A knows Z."]}]
    assert doubts == []


def test_plain_illustrations_paragraph_also_starts_a_block():
    paragraphs = [{"text": "Text.", "heading": False}, {"text": "Illustrations.", "heading": False},
                  {"text": "(a) item", "heading": False}, {"text": "(2) next sub-section", "heading": False}]
    text, blocks, _ = fetch.split_illustrations(paragraphs)
    assert text == ["Text.", "(2) next sub-section"] and blocks[0]["items"] == ["(a) item"]


def test_extract_sub_section():
    paragraphs = ["(1) one", "Explanation.—for (1)", "(2) two", "(3) three"]
    assert fetch.extract_sub_section(paragraphs, "1") == ["(1) one", "Explanation.—for (1)"]
    assert fetch.extract_sub_section(paragraphs, "3") == ["(3) three"]
    assert fetch.extract_sub_section(paragraphs, "5") is None


def _line(text, page=1, top=100.0, x0=72.0, size=11.0, markers=(), footnote=False):
    return {"page": page, "top": top, "x0": x0, "size": size, "text": text,
            "markers": list(markers), "footnote": footnote}


def test_parse_ipc_sections_from_lines():
    lines = [
        _line("299. Culpable homicide.—Whoever causes death by doing an act", top=100, x0=90),
        _line("commits the offence of culpable homicide.", top=112),
        _line("Illustration", top=135, x0=280),
        _line("(a) A lays sticks and turf over a pit.", top=150, x0=104, size=9.0),
        _line("Explanation 1.—A person who causes bodily injury", top=175, x0=90),
        _line("[300. Murder.—Except in the cases hereinafter excepted, culpable", page=2, top=50, x0=90,
              markers=["1"]),
        _line("homicide is murder.]", page=2, top=62),
        _line("STATE AMENDMENTS", page=2, top=90, x0=255),
        _line("Himachal Pradesh.—", page=2, top=110),
        _line("1. Ins. by Act 1 of 2000.", page=2, top=750, size=9.0, footnote=True),
        _line("2", page=2, top=780, x0=300),
    ]
    parsed = fetch.parse_ipc_sections(lines)
    entry = fetch.ipc_entry(parsed["299"], "2026-12-01")
    assert entry["title"] == "Culpable homicide"
    assert entry["text"] == ("Whoever causes death by doing an act commits the offence of culpable homicide.\n"
                             "Explanation 1.—A person who causes bodily injury")
    assert entry["illustrations"] == [{"after": "Whoever causes death by doing an act commits ...",
                                       "items": ["(a) A lays sticks and turf over a pit."]}]
    murder = fetch.ipc_entry(parsed["300"], "2026-12-01")
    assert murder["text"] == "Except in the cases hereinafter excepted, culpable homicide is murder."
    assert murder["amendment_footnotes"] == ["Ins. by Act 1 of 2000."]
    assert any("state amendments" in d for d in murder["uncertain"])
    assert any("footnote markers removed" in d for d in murder["uncertain"])


def test_parse_ipc_ignores_lower_numbers_and_flags_hyphen_joins():
    lines = [
        _line("300. Murder.—Text with a sword-", top=100, x0=90),
        _line("cut here.", top=112),
        _line("34. Not a heading here.—because 34 < 300", top=140, x0=90),
    ]
    parsed = fetch.parse_ipc_sections(lines)
    assert set(parsed) == {"300"}
    entry = fetch.ipc_entry(parsed["300"], "x")
    assert "sword-cut" in entry["text"]
    assert any("hyphen" in d for d in entry["uncertain"])


def test_wanted_sections_include_the_other_codes_same_numbers():
    wanted = fetch.wanted_sections([{"ipc_section": "302", "bns_section": "103(1)"}])
    assert wanted == {"IPC": ["103", "302"], "BNS": ["103", "103(1)", "302"]}
