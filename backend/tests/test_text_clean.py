"""corpus/text_clean.py: clean_v1 OCR clean-up for the corpus v2 index (synthetic text)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from corpus.ipc_detect import detect, include_sections  # noqa: E402
from corpus.text_clean import CLEANER, clean_v1  # noqa: E402

PAGE = """The respondent was tried for the murder of Keshav C
Kiimar, his friend. The Trial Court convicted.
D
STATE OF U.P. v. ANIL SINGH (SHETTY, J.] 613
SUPREME COURT REPORTS [1988] Supp. 2 S.C.R.
682
....
the order in Crimi
H nal Appeal No. 2340 of 1978. E

A perusal of the record shows the weapon in Exhibit A
was marked in Part B and listed in Schedule C"""


def test_cleaner_name() -> None:
    assert CLEANER == "clean_v1"


def test_removes_margin_letters_headers_page_numbers_and_punctuation() -> None:
    assert clean_v1(PAGE) == (
        "The respondent was tried for the murder of Keshav\n"
        "Kiimar, his friend. The Trial Court convicted.\n"
        "the order in Crimi\n"
        "nal Appeal No. 2340 of 1978.\n"
        "\n"
        "A perusal of the record shows the weapon in Exhibit A\n"
        "was marked in Part B and listed in Schedule C"
    )


@pytest.mark.parametrize("line", ["Exhibit A", "the items in Part B", "Schedule C", "see Annexure D",
                                  "A perusal of the record", "A person who"])
def test_keeps_part_letters_and_the_article(line: str) -> None:
    assert clean_v1(line) == line


def test_split_words_are_not_rejoined() -> None:
    assert clean_v1("in Crimi\nH nal Appeal") == "in Crimi\nnal Appeal"


def test_paragraph_breaks_kept() -> None:
    assert clean_v1("one.\n\ntwo.") == "one.\n\ntwo."


@pytest.mark.parametrize("text", [PAGE, "word B C", "B C word here", "x\nC\n\nD\ny E", ""])
def test_idempotent(text: str) -> None:
    once = clean_v1(text)
    assert clean_v1(once) == once


def test_never_removes_an_accepted_detector_mention() -> None:
    text = (PAGE + "\nHe was convicted under section 302 IPC. E\nF\nThe sentence under s. 302\n"
            "B of the Indian Penal Code is upheld. The plea of private defence under section 100 IPC fails.")
    raw = {(m.section, m.kind) for m in detect(text).accepted()}
    cleaned = {(m.section, m.kind) for m in detect(clean_v1(text)).accepted()}
    assert {s for s, _ in raw} <= {s for s, _ in cleaned}
    assert set(include_sections(detect(text))) <= set(include_sections(detect(clean_v1(text))))
