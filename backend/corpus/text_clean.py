"""Deterministic OCR clean-up of Supreme Court Reports text for the corpus v2 index (clean_v1).

Used only when writing the v2 chunk files. The selection (selection.py) and
every detector result used to choose documents were computed on the RAW
extracted text; the index uses this cleaned text. Words split across a line
by a margin letter ("Crimi" / "H nal") are NOT rejoined: telling a split word
from a line break between two words would need a dictionary.

Rules, applied line by line until nothing changes (so clean_v1 is idempotent):

- drop a line that is only a margin letter A-H, only a page number, only
  punctuation (1-6 symbols), or a running header: "SUPREME COURT REPORTS
  [1988] Supp. 2 S.C.R." or "STATE OF U.P. v. ANIL SINGH (SHETTY, J.) 613";
- strip a margin letter A-H at the end of a line ("... classmate. C"), unless
  the word before it names a part ("Part B", "Exhibit A", "Schedule C", ...);
- strip a margin letter B-H at the start of a line before a lowercase word
  ("H nal Appeal"). A leading "A" is kept: at the start of a line it is
  usually the article ("A perusal of ...").
"""

from __future__ import annotations

import re

CLEANER = "clean_v1"

MARGIN_LINE = re.compile(r"^[ \t]*[A-H][ \t]*$")
PAGE_NUMBER_LINE = re.compile(r"^[ \t]*\d{1,4}[ \t]*$")
PUNCTUATION_LINE = re.compile(r"^[ \t]*[^\w\s]{1,6}[ \t]*$")
SCR_HEADER = re.compile(
    r"^[ \t]*\d{0,4}[ \t]*SUPREME COURT REPORTS[ \t]*\[\d{4,5}\]?[^\n]{0,30}S\.?[ \t]?C\.?[ \t]?R\.?[ \t]*\d{0,4}[ \t]*$"
)
TITLE_HEADER = re.compile(
    r"^[ \t]*\d{0,4}[ \t]*[A-Z][A-Z0-9 .,&'@()/-]{2,80}\bv\.?[ \t]+[A-Z][A-Z0-9 .,&'@()/-]{1,80}"
    r"[(\[][A-Z .,]+,?[ \t]*(?:C\.?[ \t]?J\.?I?|J|JJ)\.?[ \t]*[\])][ \t]*\d{0,4}[ \t]*$"
)
DROP_LINE = (MARGIN_LINE, PAGE_NUMBER_LINE, PUNCTUATION_LINE, SCR_HEADER, TITLE_HEADER)
TRAILING_LETTER = re.compile(r"(?<=[a-z,.;:)\]'\"])[ \t]+[A-H][ \t]*$")
LEADING_LETTER = re.compile(r"^[ \t]*[B-H][ \t]+(?=[a-z])")
KEEP_BEFORE = re.compile(
    r"(?i)\b(?:part|schedule|exhibit|ext|ex|annexure|group|class|form|category|appendix|list|clause|item|"
    r"grade|type|section|para|paragraph|table|column|block|ward|zone|sector)\.?$"
)


def _clean_line(line: str) -> str | None:
    """The cleaned line, or None when the whole line is dropped."""
    while True:
        if any(rule.match(line) for rule in DROP_LINE):
            return None
        before = line
        m = TRAILING_LETTER.search(line)
        if m and not KEEP_BEFORE.search(line[: m.start()].rstrip()):
            line = line[: m.start()]
        line = LEADING_LETTER.sub("", line)
        if line == before:
            return line


def clean_v1(text: str) -> str:
    """Apply the clean_v1 rules. Blank lines (paragraph breaks) are kept."""
    out = []
    for line in (text or "").splitlines():
        cleaned = _clean_line(line)
        if cleaned is not None:
            out.append(cleaned)
    return "\n".join(out)
