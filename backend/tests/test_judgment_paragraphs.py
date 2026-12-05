"""judgment_reader: paragraph splitting, page markers, margin letters, chunk/excerpt mapping and
pinpoints (feat/judgment-reader P1). Hand-made fixtures shaped like corpus v2 OCR text; no corpus,
no network."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-for-judgment-paragraphs")  # auth, imported by the route
import judgment_reader as jr  # noqa: E402


def _record(text: str, doc_id: str = "1990_1_12_20", title: str = "ABID versus STATE OF U. P.") -> dict:
    return {"doc_id": doc_id, "title": title, "full_text": text, "citation": "[1990] 1 S.C.R. 12"}


def _split(text: str, **kwargs) -> jr.SplitJudgment:
    split = jr.split_judgment(_record(text, **kwargs))
    _assert_tiles(text, split)
    return split


def _assert_tiles(text: str, split: jr.SplitJudgment) -> None:
    """Blocks cover the raw text exactly, in order, with unique keys and no empty block."""
    paras = split.paragraphs
    assert paras[0].raw_from == 0 and paras[-1].raw_to == len(text)
    assert all(a.raw_to == b.raw_from for a, b in zip(paras, paras[1:]))
    assert all(p.text for p in paras)
    assert len({p.key for p in paras}) == len(paras)
    for p in paras:  # each shown character comes from the raw text at its offset (or is a joining space)
        assert len(p.offsets) == len(p.text)
        assert all(ch == " " or text[o] == ch for ch, o in zip(p.text, p.offsets))


def _by_key(split: jr.SplitJudgment) -> dict[str, jr.Paragraph]:
    return {p.key: p for p in split.paragraphs}


BODY = "The learned counsel for the appellant was heard at length on the\nfacts of the case and the evidence on record before us.\n"

NUMBERED = (
    "ABID v. STATE OF U.P.\n"
    "JUDGMENT\n"
    "1. Leave granted.\n"
    f"2. This appeal is against the judgment of the High Court.\n{BODY}"
    f"3. The prosecution case, in brief, is as follows.\n{BODY}"
    f"4. We have considered the submissions.\n{BODY}"
)


def test_splitter_version_is_frozen_name():
    assert jr.SPLITTER_VERSION == "paras_v1"


def test_court_numbered_paragraphs_with_an_intro():
    split = _split(NUMBERED)
    assert split.numbering == "court" and split.opinions == 1 and split.first_number == 1
    assert [p.key for p in split.paragraphs] == ["intro", "para-1", "para-2", "para-3", "para-4"]
    paras = _by_key(split)
    assert paras["intro"].kind == "intro" and paras["intro"].text == "ABID v. STATE OF U.P. JUDGMENT"
    assert paras["para-1"].text == "1. Leave granted."
    assert paras["para-3"].label == "para 3" and paras["para-3"].n == paras["para-3"].n_to == 3
    # hard-wrapped lines are joined with one space
    assert "heard at length on the facts of the case" in paras["para-4"].text


def test_number_after_the_judges_name_on_the_same_line():
    text = ("T. S. THAKUR, J. 1. This appeal, by special leave, arises\nin peculiar circumstances.\n"
            f"2. The High Court held otherwise.\n{BODY}3. We disagree.\n{BODY}")
    paras = _by_key(_split(text))
    assert paras["intro"].text == "T. S. THAKUR, J."
    assert paras["para-1"].text.startswith("1. This appeal, by special leave, arises in peculiar")


@pytest.mark.parametrize("judge", ["S.B. SINHA, J : 1.", "P.SATHASIVAM, CJI. 1.", "Dr. ARIJIT PASAYAT, 1."])
def test_other_judge_forms_before_para_1(judge):
    text = f"{judge} Leave granted.\n2. The appeal.\n{BODY}3. The facts.\n{BODY}"
    assert _split(text).first_number == 1


def test_stray_numbers_in_a_quote_or_list_do_not_break_the_sequence():
    text = (
        f"1. Leave granted.\n2. The injuries noted were the following:\n"
        "1. Incised wound on the left cheek.\n2. Lacerated wound on the scalp.\n3. Abrasion on the knee.\n"
        f"{BODY}3. The trial court convicted the appellant.\n{BODY}"
        f"4. The High Court quoted the earlier judgment:\n\"2. The right of private defence is\npreventive.\"\n{BODY}"
        f"5. The appeal fails.\n{BODY}"
    )
    split = _split(text)
    paras = _by_key(split)
    assert [p.n for p in split.paragraphs if p.kind == "court"] == [1, 2, 3, 4, 5]
    assert paras["para-2"].text.startswith("2. The injuries noted") and "3. Abrasion on the knee." in paras["para-2"].text
    assert paras["para-3"].text.startswith("3. The trial court convicted")
    assert "2. The right of private defence is preventive." in paras["para-4"].text


def test_numbers_lost_to_ocr_give_a_range_never_a_confident_number():
    text = "".join(f"{n}. Paragraph {n} of the judgment.\n{BODY}" for n in (1, 2, 3, 5, 6))
    paras = _by_key(_split(text))
    assert paras["para-3"].label == "paras 3–4" and (paras["para-3"].n, paras["para-3"].n_to) == (3, 4)
    assert "para-4" not in paras and paras["para-5"].label == "para 5"


def test_ocr_junk_before_the_number_is_tolerated():
    text =f"1. Leave granted.\n{BODY}·2. Background facts.\n{BODY}. 3. Next.\n{BODY}4 . .Putting it shortly.\n{BODY}"
    split = _split(text)
    assert [p.n for p in split.paragraphs if p.kind == "court"] == [1, 2, 3, 4]


def test_paragraph_one_lost_to_ocr_stays_in_the_intro():
    text = ("Ujjal Bhuyan, J.\nThis appeal is directed against the judgment.\n"
            f"2. In the sessions trial the appellant was convicted.\n{BODY}3. Prosecution case.\n{BODY}"
            + "".join(f"{n}. Discussion {n}.\n{BODY}" for n in range(4, 8)))
    split = _split(text)
    assert split.first_number == 2
    assert split.paragraphs[0].kind == "intro" and "This appeal is directed" in split.paragraphs[0].text


def test_a_separate_opinion_restarts_at_one_after_a_judges_name():
    first = "".join(f"{n}. Opinion one, paragraph {n}.\n{BODY}" for n in range(1, 5))
    text = (f"R. BANUMATHI, J.\n{first}Bharat Singh stand dismissed.\n"
            "T. S. THAKUR, J. 1. I have had the advantage of going\nthrough the order.\n"
            f"2. Exception 2 to Section 300.\n{BODY}3. Section 99 of the Code.\n{BODY}")
    split = _split(text)
    assert split.opinions == 2
    keys = [p.key for p in split.paragraphs]
    assert keys == ["intro", "para-1", "para-2", "para-3", "para-4", "op2-intro", "op2-para-1", "op2-para-2",
                    "op2-para-3"]
    paras = _by_key(split)
    assert paras["op2-intro"].text == "T. S. THAKUR, J." and paras["op2-intro"].opinion == 2
    assert paras["para-4"].text.endswith("Bharat Singh stand dismissed.")
    assert jr.pinpoint("[2015] 7 S.C.R. 268", paras["op2-para-3"], split.opinions) == "[2015] 7 S.C.R. 268, opinion 2, para 3"


def test_a_restarted_list_without_a_judges_name_is_not_an_opinion():
    text = "".join(f"{n}. Paragraph {n}.\n{BODY}" for n in range(1, 5))
    text += "following injuries :\n1. A big incised wound.\n2. A cut.\n3. An abrasion.\n"
    split = _split(text)
    assert split.opinions == 1 and [p.n for p in split.paragraphs if p.kind == "court"] == [1, 2, 3, 4]


UNNUMBERED = (
    "BosE J.-The main question in this case is whe-\n"
    "ther there is a right of private defence. Most of the\nfacts are not in dispute.\n"
    + "A communal riot broke out at Katni on the 5th of\nMarch, 1950, between some refugees resident in\n" * 6
    + "the town and the local residents of that place.\nIt was over.\n"
    + "From this place he went on to Subash Chowk, the\nlocality in which the appellant's shop is situate.\n" * 6
    + "The appeal is allowed.\n"
)


def test_unnumbered_judgment_falls_back_to_parts():
    split = _split(UNNUMBERED, doc_id="1952_1_567_572")
    assert split.numbering == "parts" and split.first_number is None
    assert all(p.kind == "part" for p in split.paragraphs)
    assert [p.label for p in split.paragraphs] == [f"part {k}" for k in range(1, len(split.paragraphs) + 1)]
    assert len(split.paragraphs) >= 2  # "It was over." is a short line ending a sentence
    assert split.paragraphs[0].text.startswith("BosE J.-The main question in this case is whether there")


def test_long_part_is_split_at_a_sentence_end_not_after_an_abbreviation():
    sentence = "Mr. Kohli argued that s. 302 applied to the facts of the case. "
    text = sentence * 120
    split = _split(text)
    assert len(split.paragraphs) > 1
    assert all(len(p.text) <= jr.PART_MAX_CHARS + len(sentence) for p in split.paragraphs)
    assert all(p.text.startswith("Mr. Kohli") for p in split.paragraphs)


# --- text from the next law report ---------------------------------------------------------------

NEXT_REPORT = (
    "".join(f"{n}. Paragraph {n} of this judgment.\n{BODY}" for n in range(1, 5))
    + "this appeal is dismissed.\nB.K.M Appeal dismissed.\n"
    + "M.N. DAMANI\nv.\nS.K. SINHA AND ORS.\nMAY 2, 2001\n[D.P. MOHAPATRA AND SHIVARAJ V. PATIL, JJ.]\n"
    + "Code of Criminal Procedure, 1973-Section 482-Quashing of proceedings.\n"
    + "1. Leave granted.\n2. The respondents were accused.\n3. Another case altogether.\n"
)


def test_text_from_the_next_report_is_its_own_block():
    split = _split(NEXT_REPORT, doc_id="2001_3_409_423", title="RAJU versus STATE OF HARYANA")
    last = split.paragraphs[-1]
    assert last.kind == "other_report" and last.key == "other-report"
    assert last.n is None and last.label == "" and last.text.startswith("M.N. DAMANI v. S.K. SINHA AND ORS.")
    assert split.other_report_from == last.raw_from
    # its "1. 2. 3." are not this judgment's paragraphs
    assert [p.n for p in split.paragraphs if p.kind == "court"] == [1, 2, 3, 4]
    assert split.paragraphs[-2].text.endswith("B.K.M Appeal dismissed.")
    assert jr.pinpoint("[2001] 3 S.C.R. 409", last) is None


def test_a_chunk_reaching_into_the_next_report_is_reported():
    split = _split(NEXT_REPORT, doc_id="2001_3_409_423", title="RAJU versus STATE OF HARYANA")
    found = jr.locate_text(NEXT_REPORT, "B.K.M Appeal dismissed. M.N. DAMANI v. S.K. SINHA")
    assert [p.kind for p in jr.paragraphs_for(split, *found)] == ["court", "other_report"]


def test_the_records_own_cause_title_is_not_another_report():
    text = ("Appeal dismissed.\nRAJU\nv.\nSTATE OF HARYANA\nMAY 2, 2001\n[M.B. SHAH AND BRIJESH KUMAR, JJ.]\n"
            + "".join(f"{n}. Paragraph {n}.\n{BODY}" for n in range(1, 5)))
    split = _split(text, doc_id="2001_3_409_423", title="RAJU versus STATE OF HARYANA")
    assert split.other_report_from is None and all(p.kind != "other_report" for p in split.paragraphs)


def test_a_v_line_inside_the_judgment_is_not_another_report():
    # old SCR side notes put "v." on its own line mid-text; no end marker before it
    text = "".join(f"{n}. Paragraph {n}.\n{BODY}" for n in range(1, 3)) + "Amjad Khan\nv.\nThe State.\n" + \
           "".join(f"{n}. Paragraph {n}.\n{BODY}" for n in range(3, 5))
    assert _split(text).other_report_from is None


# --- page headers -------------------------------------------------------------------------------

PAGED = (
    "1. Leave granted.\n" + BODY
    + "568 SUPREME COURT REPORTS [1952]\n"
    + "2. The appellant fired a gun.\n" + BODY
    + "ABID v. STATE OF U. P. (Bose J.) 569\n"
    + "3. The High Court convicted him.\n" + BODY
    + "999 SUPREME COURT REPORTS [1952]\n"  # outside 567-572: kept
    + "571 SUPREME COURT REPORTS [1952]\n"
    + "570 SUPREME COURT REPORTS [1952]\n"  # goes down: kept
    + "4. The appeal is allowed under section 302 of the Code 572\n" + BODY  # not a header shape: kept
)


def test_page_headers_in_range_and_going_up_are_hidden_page_markers():
    split = _split(PAGED, doc_id="1952_1_567_572", title="ABID versus STATE OF U. P.")
    assert [p for _, p in split.page_markers] == [568, 569, 571]
    assert split.hidden_lines == ["568 SUPREME COURT REPORTS [1952]", "ABID v. STATE OF U. P. (Bose J.) 569",
                                  "571 SUPREME COURT REPORTS [1952]"]
    shown = " ".join(p.text for p in split.paragraphs)
    assert "568 SUPREME" not in shown and "(Bose J.) 569" not in shown
    assert "999 SUPREME COURT REPORTS" in shown and "570 SUPREME COURT REPORTS" in shown
    assert "section 302 of the Code 572" in shown
    paras = _by_key(split)
    assert (paras["para-1"].page_from, paras["para-1"].page_to) == (567, 567)
    assert (paras["para-2"].page_from, paras["para-2"].page_to) == (568, 568)
    assert (paras["para-4"].page_from, paras["para-4"].page_to) == (571, 572)  # 572's header not found


def test_ocr_damaged_and_digital_headers():
    text = ("1. Leave granted.\n" + BODY + "13 SUPllEMB COURT REPORTS [1990] 1 S.C.R.\n"
            + "2. Facts.\n" + BODY + "[1990] 1 S.C.R. 14\nAbid v. The State of U.P.\n"
            + "3. Discussion.\n" + BODY + "15 [1990] 1 S.C.R.\nDigital Supreme Court Reports\n"
            + "4. Result.\n" + BODY)
    split = _split(text, doc_id="1990_1_12_20")
    assert [p for _, p in split.page_markers] == [13, 14, 15]
    shown = " ".join(p.text for p in split.paragraphs)
    for gone in ("SUPllEMB", "S.C.R. 14", "Abid v. The State", "Digital Supreme Court Reports"):
        assert gone not in shown


def test_glued_title_words_in_an_odd_page_header():
    text = "1. Leave.\n" + BODY + "SURESHCHANDRA v. STATEOFU.P. 761\n2. Facts.\n" + BODY + "3. End.\n" + BODY
    split = _split(text, doc_id="S_2005_1_759_764", title="SURESH CHANDRA versus STATE OF UTTAR PRADESH")
    assert [p for _, p in split.page_markers] == [761]


def test_no_page_markers_means_no_page():
    split = _split(NUMBERED)
    assert all(p.page_from is None and p.page_to is None for p in split.paragraphs)


@pytest.mark.parametrize("doc_id, expected", [("1952_1_567_572", (567, 572)), ("S_2002_1_718_730", (718, 730)),
                                              ("not-a-doc-id", None), ("1952_1_572_567", None)])
def test_page_range_of(doc_id, expected):
    assert jr.page_range_of(doc_id) == expected


# --- margin letters -----------------------------------------------------------------------------


@pytest.mark.parametrize("line, shown", [
    ("A person who causes death is guilty.", "A person who causes death is guilty."),
    ("B. K. Mukherjea J. delivered the judgment.", "B. K. Mukherjea J. delivered the judgment."),
    ("A B C were the accused.", "A B C were the accused."),
    ("A ·communal riot broke out at Katni.", "A ·communal riot broke out at Katni."),
    ("A deadly weapon was used.", "A deadly weapon was used."),
    ("It is in Part C", "It is in Part C"),
    ("as set out in Schedule H", "as set out in Schedule H"),
    ("G PWs 17 and 19 were aware of the fact", "PWs 17 and 19 were aware of the fact"),
    ("B For, s. 99 of the Indian Penal Code", "For, s. 99 of the Indian Penal Code"),
    ("A the Displaced Persons Act", "the Displaced Persons Act"),
    ("D· 21. It may be stated", "21. It may be stated"),
    ("A “quoted words”", "A “quoted words”"),
    ("E “quoted words”", "“quoted words”"),
    ("conferring revisional power on the High Court under s. 435 H",
     "conferring revisional power on the High Court under s. 435 H"),
    ("my report as follows:- H", "my report as follows:-"),
    ("the appellant and the deceased H", "the appellant and the deceased"),
    ("the choice of jurors, · C", "the choice of jurors,"),
])
def test_margin_letters_are_stripped_only_when_clearly_margin(line, shown):
    left, right = jr._strip_margin(line)
    assert line[left:right] == shown


def test_margin_letter_before_a_paragraph_number():
    text = f"1. Leave granted.\n{BODY}G 2. Therefore we hold.\n{BODY}H 3. The end.\n{BODY}"
    paras = _by_key(_split(text))
    assert paras["para-2"].text.startswith("2. Therefore we hold.")


@pytest.mark.parametrize("raw, shown", [
    ("whe-\nther there is", "whether there is"),
    ("released the cattle would face serious conse- H\nquences of it", "released the cattle would face serious consequences of it"),
    ("the right of self-\ndefence is", "the right of self-defence is"),
    ("the Anti-\nCorruption Bureau", "the Anti-Corruption Bureau"),
    ("the witness was re-\nexamined", "the witness was re-examined"),
    ("the sentence -\nwhich is", "the sentence - which is"),
])
def test_line_joining(raw, shown):
    split = _split(raw)
    assert split.paragraphs[0].text == shown


# --- locating chunks and excerpts ---------------------------------------------------------------


def test_normalise_with_offsets_round_trips():
    raw = "  The  accused\n\nfired\t a gun.\n"
    norm, offsets = jr.normalise_with_offsets(raw)
    assert norm == " ".join(raw.split()) == "The accused fired a gun."
    assert len(offsets) == len(norm)
    assert all(ch == " " or raw[o] == ch for ch, o in zip(norm, offsets))


def test_a_chunk_maps_to_the_paragraphs_it_covers():
    split = _split(NUMBERED)
    chunk = " ".join("2. This appeal is against the judgment of the High Court.\n".split() + BODY.split()
                     + "3. The prosecution case,".split())
    found = jr.locate_text(NUMBERED, chunk)
    assert found is not None
    assert [p.key for p in jr.paragraphs_for(split, *found)] == ["para-2", "para-3"]
    ranges = jr.display_ranges(split, *found)
    paras = _by_key(split)
    assert [r["key"] for r in ranges] == ["para-2", "para-3"]
    assert paras["para-3"].text[ranges[1]["from"]:ranges[1]["to"]] == "3. The prosecution case,"


def test_a_claim_excerpt_with_ellipses_maps_inside_its_chunk():
    split = _split(NUMBERED)
    chunk_range = jr.locate_text(NUMBERED, " ".join(f"4. We have considered the submissions.\n{BODY}".split()))
    excerpt = "…heard at length on the facts of the case…"
    found = jr.locate_text(NUMBERED, excerpt, within=chunk_range)
    [r] = jr.display_ranges(split, *found)
    assert r["key"] == "para-4" and _by_key(split)["para-4"].text[r["from"]:r["to"]] == "heard at length on the facts of the case"
    # the same words in para 2 are not picked when the search is limited to para 4's chunk
    assert jr.locate_text(NUMBERED, excerpt)[0] < found[0]


def test_text_that_is_not_in_the_judgment_is_not_located():
    assert jr.locate_text(NUMBERED, "words that never appear") is None
    assert jr.locate_text(NUMBERED, "…") is None


def test_a_highlight_skips_hidden_header_lines():
    split = _split(PAGED, doc_id="1952_1_567_572")
    found = jr.locate_text(PAGED, "before us. 568 SUPREME COURT REPORTS [1952] 2. The appellant")
    ranges = jr.display_ranges(split, *found)
    assert [r["key"] for r in ranges] == ["para-1", "para-2"]
    para2 = _by_key(split)["para-2"]
    assert para2.text[ranges[1]["from"]:ranges[1]["to"]] == "2. The appellant"


# --- pinpoints ----------------------------------------------------------------------------------


def _para(**fields) -> jr.Paragraph:
    base = dict(key="x", kind="court", n=12, n_to=12, opinion=1, label="para 12", page_from=None, page_to=None,
                raw_from=0, raw_to=1)
    base.update(fields)
    return jr.Paragraph(**base)


@pytest.mark.parametrize("paragraph, opinions, expected", [
    (_para(), 1, "[1983] 2 S.C.R. 690, para 12"),
    (_para(n=8, n_to=9, label="paras 8–9"), 1, "[1983] 2 S.C.R. 690, paras 8–9"),
    (_para(opinion=2, n=3, n_to=3, label="para 3"), 2, "[1983] 2 S.C.R. 690, opinion 2, para 3"),
    (_para(opinion=1), 2, "[1983] 2 S.C.R. 690, opinion 1, para 12"),
    (_para(kind="part", label="part 4", page_from=571, page_to=571), 1, "[1983] 2 S.C.R. 690, at 571"),
    (_para(kind="part", label="part 4", page_from=571, page_to=572), 1, "[1983] 2 S.C.R. 690, at 571–572"),
    (_para(kind="part", label="part 4"), 1, "[1983] 2 S.C.R. 690"),
    # a wider range (page headers missing): the citation alone, as the reader shows no page
    (_para(kind="part", label="part 4", page_from=571, page_to=573), 1, "[1983] 2 S.C.R. 690"),
    (_para(kind="part", label="part 1", page_from=690, page_to=698), 1, "[1983] 2 S.C.R. 690"),
    (_para(kind="intro", label="", page_from=690, page_to=698), 1, "[1983] 2 S.C.R. 690"),
    (_para(kind="intro", label="", page_from=690, page_to=None), 1, "[1983] 2 S.C.R. 690, at 690"),
    (_para(kind="intro", label="", page_from=690, page_to=690), 1, "[1983] 2 S.C.R. 690, at 690"),
])
def test_pinpoint(paragraph, opinions, expected):
    assert jr.pinpoint("[1983] 2 S.C.R. 690", paragraph, opinions) == expected


def test_public_paragraph_shape_has_no_offsets():
    data = _split(NUMBERED).paragraphs[1].public()
    assert "offsets" not in data
    assert set(data) == {"key", "kind", "n", "n_to", "opinion", "label", "page_from", "page_to", "raw_from",
                         "raw_to", "text"}
