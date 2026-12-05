"""Judgment reader: split a corpus judgment into paragraphs and point to the paragraph a chunk or
excerpt came from (feat/judgment-reader).

Display only. Stored text is never changed: every paragraph keeps raw offsets into the record's
``full_text`` and the display text is built from them (page headers and SCR margin letters left
out, hard-wrapped lines joined). Chunks, BM25, prompts and the citation checker do not use this.

Paragraphs:
- "court": the court's own numbering, accepted only as a validated chain 1, 2, 3 ... (at most
  ``MAX_GAP`` numbers lost to OCR between two found numbers, at least ``MIN_COURT_PARAS`` found,
  covering ``MIN_COVERAGE`` of 1..last). A block where OCR lost numbers is "paras 8-9", never a
  confident "para 8". A restart at 1 right after a judge's name is a separate opinion.
- "part": everything else. Generated blocks, labelled "part N"; they are not the court's numbers
  and may change with ``SPLITTER_VERSION``.
- "intro": text before the first numbered paragraph (cause title, bench, judge's name).

Pages: SCR running headers whose page number lies in the doc_id's page range and goes up are page
markers (and are hidden). Anything unsure stays in the text.
"""

from __future__ import annotations

import bisect
import difflib
import re
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

import config
from auth import CurrentUser, get_current_user

SPLITTER_VERSION = "paras_v1"

MAX_GAP = 2  # numbers lost to OCR between two found paragraph numbers
MIN_COURT_PARAS = 3
MIN_COVERAGE = 0.8  # found numbers / last number
LIST_ITEM_CHARS = 400  # "2." this close after "1." looks like a list item (see _best_chain)
LIST_PENALTY = 0.5
PART_MIN_CHARS = 400
PART_MAX_CHARS = 2500
PART_TARGET_CHARS = 1500
SHORT_LINE_RATIO = 0.75  # a line this much shorter than the median can end a part

# --- page headers -------------------------------------------------------------------------------

_DOC_ID = re.compile(r"^(?:S_)?(\d{4})_[^_]+_(\d+)_(\d+)$")
_EVEN_HEADER = re.compile(r"^\s*(\d{1,4})\s+(?:DIGITAL\s+)?SUPREME\s+COURT\s+REPORTS\b", re.I)
_SCR_HEADER = re.compile(r"^\s*S\.?\s*C\.?\s*R\.?\s+SUPREME\s+COURT\s+REPORTS\s+(\d{1,4})\s*$", re.I)
_DIGITAL_HEADER = re.compile(
    r"^\s*(\d{1,4})\s+\[\d{4}\]\s+(?:SUPP\.?\s*)?(?:\d{1,2}\s+)?S\.?\s*C\.?\s*R\.?\s*$", re.I)
# Digital SCR odd page: "[2024] 2 S.C.R. 671" (the case title follows on its own line).
_DIGITAL_ODD_HEADER = re.compile(
    r"^\s*\[\d{4}\]\s+(?:SUPP\.?\s*)?(?:\d{1,2}\s+)?S\.?\s*C\.?\s*R\.?\s+(\d{1,4})\s*$", re.I)
# Small words allowed in lower case in a running title line ("Ram Singh v. The State of U.P.").
_TITLE_SMALL = frozenset("v v. vs vs. versus of and & the anr. ors. anr ors etc. etc @ alias".split())
# OCR-damaged even-page header: "396 SUPREME cou~u REPORTS [1977] 3 S.C.R." (page, three words, year).
_EVEN_HEADER_FUZZY = re.compile(r"^\s*(\d{1,4})\s+\S{5,9}\s+\S{3,6}\s+\S{5,9}\s*[\[(]\s*\d{4}\s*[\])]")
_ODD_HEADER = re.compile(r"^(?P<title>.{3,110}?)\s*(?P<page>\d{1,4})\s*$")
_BRACKETED = re.compile(r"[\[(][^\])]*[\])]")
_VERSUS = re.compile(r"v\.|\bvs?\b|versus", re.I)
_COMPANION = re.compile(r"^\s*(?:digital\s+)?supreme\s+court\s+reports\s*$|^\s*\[[^\]]{2,80}J\.?\]\s*$",
                        re.I)

# --- margin letters (SCR prints A-H in the margin; OCR glues them to the line) -------------------

_FUNCTION_WORDS = frozenset(
    "a an and as at be been by for from had has he her his in is it its not of on or she that the "
    "their they this to was were which with".split())
_LABEL_WORDS = frozenset(
    "annex annexure appendix article category chapter class clause column ex exhibit exh form "
    "group item list model order para paragraph part rule schedule section table type".split())
_MARGIN_START = re.compile(r"^(?P<letter>[A-H])(?P<sep>[ \t]?[·•“‘][ \t]*|[ \t]+)(?P<rest>\S.*)?$")
_MARGIN_END = re.compile(r"(?P<before>\S*)[ \t]+(?P<mark>[·•][ \t]*)?(?P<letter>[A-H])[ \t]*$")

# --- paragraph numbers --------------------------------------------------------------------------

# OCR puts junk before numbers ("·3.", ". 6.", "-- :.., 11.") and garbles the stop ("40 . .Putting",
# "52, In State"); the chain validator throws out anything that does not fit the sequence.
_NUM_AT_START = re.compile(
    r"^[^\w\n\"'“‘(\[]{0,8}?\s*(\d{1,3})\s?(?:\.(?:\s?\.)*\s*|,\s+)(?=[A-Z\"'(\[“‘])")
# "THAKUR, J. 1.", "SINHA, J : 1.", "SATHASIVAM, CJI. 1.", "ARIJIT PASAYAT, 1."
_NUM_AFTER_JUDGE = re.compile(
    r"(?:\bJ\.?\s*[-:–—]?|\bCJI\.?\s*[-:–—]?|\b[A-Z]{3,},)\s*(\d{1,3})\s?\.\s+(?=[A-Z\"'(“])")
# A judge's name ending the text before a number on the same line: "dismissed. T. S. THAKUR, J. 1."
_JUDGE_NAME_TAIL = re.compile(r"((?:[A-Z][\w.'@-]*\.?\s+){0,5}[A-Z][\w.'@-]*,?\s*(?:C\.\s*)?J\.)\s*[-:–—]?\s*$")
_JUDGE_LINE = re.compile(
    r"^\s*(?:[A-Z][A-Za-z.'@\- ]{1,60},?\s*(?:C\.\s*)?J\.?\s*[:\-–—.]?|"
    r"J\s*U\s*D\s*G\s*M\s*E\s*N\s*T|JUDGMENT|O\s*R\s*D\s*E\s*R)\s*$")
_TERMINAL = re.compile(r"[.:;\"'”’?)]\s*$")
_SENTENCE_END = re.compile(r"[.?!][\"'”’]?\s+(?=[A-Z\"“])")
_ABBREVIATIONS = frozenset(
    "mr mrs dr no nos sec ss art arts vol ltd j co v vs smt shri ex hon'ble st cl sub ors anr "
    "etc viz i.e e.g cr crl".split())


@dataclass
class Line:
    start: int  # raw offset of the line
    end: int  # raw offset after the line (before "\n")
    content_from: int  # raw offsets of the line without margin letters
    content_to: int
    hidden: bool = False  # page header or its companion line
    page: int | None = None  # page number, when this line is an accepted page header


@dataclass
class Paragraph:
    key: str  # "para-12", "op2-para-3", "part-7", "intro", "op2-intro"
    kind: str  # "court" | "part" | "intro" | "other_report"
    n: int | None
    n_to: int | None  # last number when OCR lost numbers ("paras 8-9"), else == n
    opinion: int  # 1-based; >1 only for a separate opinion; 0 for other_report
    label: str  # "para 12", "paras 8-9", "part 7", ""
    page_from: int | None
    page_to: int | None
    raw_from: int
    raw_to: int
    text: str = ""
    offsets: list[int] = field(default_factory=list, repr=False)  # raw offset of each text char

    def public(self) -> dict[str, Any]:
        data = asdict(self)
        data.pop("offsets")
        return data


@dataclass
class SplitJudgment:
    doc_id: str
    numbering: str  # "court" | "parts"
    opinions: int
    # 1, or 2 when the scan lost "1." (para 1's text is then in the intro block); None for parts
    first_number: int | None
    # raw offset where text from the next law report starts (an "other_report" block), or None
    other_report_from: int | None
    paragraphs: list[Paragraph]
    page_markers: list[tuple[int, int]]  # (raw offset, page)
    hidden_lines: list[str]  # header lines left out of the display (for the check script)
    margin_lines: list[tuple[str, str]]  # (line, line without margin letters), for the check script
    page_range: tuple[int, int] | None
    splitter_version: str = SPLITTER_VERSION


# --- pages -------------------------------------------------------------------------------------


def page_range_of(doc_id: str) -> tuple[int, int] | None:
    """First and last SCR page from a doc_id like "1952_1_567_572" or "S_2002_1_718_730"."""
    match = _DOC_ID.match(doc_id or "")
    if not match:
        return None
    first, last = int(match.group(2)), int(match.group(3))
    return (first, last) if first <= last else None


def _title_words(title: str) -> set[str]:
    return {w for w in re.findall(r"[A-Z]{4,}", (title or "").upper()) if w not in {"VERSUS", "STATE"}}


def _header_page(text: str, title_words: set[str]) -> int | None:
    """The page number if ``text`` has the shape of an SCR running header, else None."""
    for pattern in (_EVEN_HEADER, _SCR_HEADER, _DIGITAL_HEADER, _DIGITAL_ODD_HEADER):
        match = pattern.match(text)
        if match:
            return int(match.group(1))
    match = _EVEN_HEADER_FUZZY.match(text)
    if match and _mostly_upper(_BRACKETED.sub(" ", text)):
        return int(match.group(1))
    match = _ODD_HEADER.match(text)
    if match and title_words:
        # "PIATAP v. U.P. STATE (A.lagiriswami, I.) 139": the case title in capitals (judge's name
        # in brackets ignored), "v." and a word close to one of the record's title words.
        title = _BRACKETED.sub(" ", match.group("title"))
        if _mostly_upper(title) and _VERSUS.search(title) and _shares_title_word(title, title_words):
            return int(match.group("page"))
    return None


def _mostly_upper(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c.isupper() for c in letters) / len(letters) >= 0.6


def _shares_title_word(text: str, title_words: set[str]) -> bool:
    upper = text.upper()
    if any(w in upper for w in title_words):  # also finds words OCR glued together: "SURESHCHANDRA"
        return True
    words = re.findall(r"[A-Z]{4,}", upper)
    return any(difflib.get_close_matches(w, title_words, n=1, cutoff=0.75) for w in words)


def _is_title_line(text: str, title_words: set[str]) -> bool:
    """A running title on its own line, as digital SCR prints it under the page number:
    "Ram Singh v. The State of U.P." (short, "v.", every word capitalised but small words)."""
    text = text.strip()
    if not text or len(text) > 90 or not _VERSUS.search(text) or not _shares_title_word(text, title_words):
        return False
    words = [w for w in text.split() if any(c.isalpha() for c in w)]
    return all(w[0].isupper() or w.lower() in _TITLE_SMALL for w in words)


def _mark_pages(raw: str, lines: list[Line], doc_id: str, title: str) -> tuple[list[tuple[int, int]], list[str]]:
    """Accept a header only when its number is in the doc_id page range AND goes up; hide it and
    an adjacent companion line ("Digital Supreme Court Reports", "[T.S. THAKUR, J.]")."""
    pages = page_range_of(doc_id)
    if pages is None:
        return [], []
    first, last = pages
    words = _title_words(title)
    markers, hidden, current = [], [], first
    for index, line in enumerate(lines):
        text = raw[line.start:line.end]
        page = _header_page(text, words)
        if page is None or not (current < page <= last):
            continue
        current = page
        line.hidden, line.page = True, page
        markers.append((line.start, page))
        hidden.append(text.strip())
        for near in lines[max(0, index - 2):index + 3]:
            near_text = raw[near.start:near.end]
            if not near.hidden and (_COMPANION.match(near_text) or _is_title_line(near_text, words)):
                near.hidden = True
                hidden.append(raw[near.start:near.end].strip())
    return markers, hidden


def _page_span(position: int, markers: list[tuple[int, int]], first: int, last: int) -> tuple[int, int]:
    """(lowest, highest) page the raw ``position`` can be on, given the accepted markers."""
    starts = [m[0] for m in markers]
    i = bisect.bisect_right(starts, position) - 1
    low = first if i < 0 else markers[i][1]
    # Up to the page before the next marker; after the last marker, up to the last page (a page
    # whose header was not found keeps the span open rather than guessing).
    high = markers[i + 1][1] - 1 if i + 1 < len(markers) else last
    return low, max(low, high)


# --- margin letters ----------------------------------------------------------------------------


def _strip_margin(text: str) -> tuple[int, int]:
    """(left, right) cut of a line's text, leaving out SCR margin letters only when clearly margin.

    Line start: "B For, s. 99", "G PWs 17", "D· 21.", "A 5. The ...", "A the Displaced" (A only
    before a function word or a digit: "A person who ..." and "A ·communal riot" stay); never a letter followed
    by "." or "," ("B. K. Mukherjea J."), never a lone single-letter next token ("A B C").
    Line end: "conse- H", "sec- G", "· C", "the appellant H" (B-H after a lower-case word that
    is not a label such as "Part C" or "Schedule H"; A only after a hyphen or bullet).
    """
    left, right = 0, len(text)
    match = _MARGIN_START.match(text)
    if match and match.group("rest"):
        letter, sep, rest = match.group("letter"), match.group("sep"), match.group("rest")
        first_token = rest.split()[0]
        bullet = sep.strip() != ""
        word = first_token.strip("\"'“‘,;:").lower()
        is_initial = len(first_token.rstrip(".,")) == 1 and first_token[:1].isupper()
        if letter == "A":
            # "A" is also the article ("A ·communal riot broke out"): a bullet is not enough.
            strip = first_token[:1].isdigit() or word in _FUNCTION_WORDS
        elif bullet:
            strip = True
        else:
            strip = not is_initial
        if strip:
            left = match.start("rest")
            quote = next((q for q in "“‘" if q in sep), None)
            if quote:
                left = match.start("sep") + sep.index(quote)  # keep the opening quote
    match = _MARGIN_END.search(text, left)
    if match and match.start("letter") > left:
        before = match.group("before")
        letter = match.group("letter")
        hyphen = before.endswith(("-", "­")) or match.group("mark") or before in {"·", "•", "!", "I"}
        lower_word = re.fullmatch(r"[a-z][a-z'\-]*[.,;:]?", before) and before.rstrip(".,;:-").lower() not in _LABEL_WORDS
        if hyphen or (letter != "A" and lower_word):
            right = len(text[:match.end("before")].rstrip(" \t·•"))  # keep the word before
    return left, max(left, right)


# --- lines -------------------------------------------------------------------------------------


def _lines(raw: str) -> tuple[list[Line], list[tuple[str, str]]]:
    lines, strips, start = [], [], 0
    for piece in raw.split("\n"):
        end = start + len(piece)
        left, right = _strip_margin(piece)
        if left or right < len(piece.rstrip()):
            strips.append((piece, piece[left:right]))
        lines.append(Line(start=start, end=end, content_from=start + left, content_to=start + right))
        start = end + 1
    return lines, strips


# Prefixes written with a hyphen: a line ending "self-" goes on "self-defence", not "selfdefence".
_KEEP_HYPHEN = frozenset(
    "self non co ex cross re pre post anti counter so well ill half quasi sub inter semi vice "
    "cum de mis multi over under out off on up by".split())


def _word_before(chars: list[str]) -> str:
    """The word before the trailing hyphen in ``chars``, lower-cased."""
    k = len(chars) - 2
    while k >= 0 and chars[k].isalpha():
        k -= 1
    return "".join(chars[k + 1:-1]).lower()


def _display(raw: str, lines: list[Line], line_starts: list[int], raw_from: int, raw_to: int) -> tuple[str, list[int]]:
    """Display text of raw[raw_from:raw_to]: hidden lines and margin letters out, lines joined
    with one space, "whe-\\nther" joined when the next line starts lower-case, spaces collapsed.
    Returns the text and, for each of its characters, the raw offset it came from."""
    chars: list[str] = []
    offsets: list[int] = []
    i = max(0, bisect.bisect_right(line_starts, raw_from) - 1)
    while i < len(lines) and lines[i].start < raw_to:
        line = lines[i]
        i += 1
        if line.hidden:
            continue
        a, b = max(raw_from, line.content_from), min(raw_to, line.content_to)
        if a >= b:
            continue
        segment = raw[a:b]
        if chars:
            first = segment.lstrip()[:1]
            word_hyphen = chars[-1] in "-­" and len(chars) > 1 and chars[-2].isalpha()
            if word_hyphen and first.islower() and _word_before(chars) not in _KEEP_HYPHEN:
                chars.pop()  # "whe-" + "ther" -> "whether"
                offsets.pop()
            elif word_hyphen:
                pass  # "self-" + "defence", "Anti-" + "Corruption": keep the hyphen, no space
            elif chars[-1] != " ":
                chars.append(" ")
                offsets.append(a)
        for k, ch in enumerate(segment):
            if ch.isspace():
                if chars and chars[-1] != " ":
                    chars.append(" ")
                    offsets.append(a + k)
                continue
            chars.append(ch)
            offsets.append(a + k)
    while chars and chars[-1] == " ":
        chars.pop()
        offsets.pop()
    while chars and chars[0] == " ":
        chars.pop(0)
        offsets.pop(0)
    return "".join(chars), offsets


# --- court numbering ---------------------------------------------------------------------------


@dataclass
class _Candidate:
    n: int
    boundary: int  # where the paragraph starts in the raw text
    line: int
    judge_signal: bool  # right after a judge's name (an opinion can start here)
    weight: float


def _candidates(raw: str, lines: list[Line]) -> list[_Candidate]:
    found: list[_Candidate] = []
    previous_text = ""
    recent: list[str] = []  # last visible line texts
    for index, line in enumerate(lines):
        if line.hidden:
            continue
        text = raw[line.content_from:line.content_to]
        if not text.strip():
            continue
        judge_before = any(_JUDGE_LINE.match(t) for t in recent[-3:])
        match = _NUM_AT_START.match(text)
        if match:
            terminal = bool(_TERMINAL.search(previous_text)) or not previous_text
            found.append(_Candidate(int(match.group(1)), line.start, index, judge_before,
                                    1.0 + (0.5 if terminal else 0.0)))
        for match in _NUM_AFTER_JUDGE.finditer(text):
            if match.start() == 0 and _NUM_AT_START.match(text):
                continue
            found.append(_Candidate(int(match.group(1)), line.content_from + match.start(1), index, True, 1.5))
        previous_text = text
        recent.append(text)
    found.sort(key=lambda c: c.boundary)
    return found


def _best_chain(cands: list[_Candidate]) -> list[_Candidate]:
    """Highest-scoring chain starting at 1 (or 2: "1." lost to OCR), each step +1..+(MAX_GAP+1),
    each lost number costing 0.6. Linear in the candidates: best chain end per number so far.

    A list inside a paragraph ("the following injuries: 1. ... 2. ... 3. ...") can tie with the
    real numbers. A candidate whose nearest neighbour before it is its own n-1, close by, looks
    like a list item: reaching it from any other n-1 costs LIST_PENALTY."""
    best_end: dict[int, tuple[float, int]] = {}
    score = [float("-inf")] * len(cands)
    prev = [-1] * len(cands)
    for j, cand in enumerate(cands):
        if cand.n in (1, 2):
            score[j] = cand.weight - (0.6 if cand.n == 2 else 0.0)
        list_like = (j > 0 and cands[j - 1].n == cand.n - 1
                     and cand.boundary - cands[j - 1].boundary < LIST_ITEM_CHARS)
        for step in range(1, MAX_GAP + 2):
            entry = best_end.get(cand.n - step)
            if entry is not None:
                value = entry[0] + cand.weight - 0.6 * (step - 1)
                if list_like and entry[1] != j - 1:
                    value -= LIST_PENALTY
                if value > score[j]:
                    score[j], prev[j] = value, entry[1]
        if score[j] > float("-inf"):
            current = best_end.get(cand.n)
            if current is None or score[j] > current[0]:
                best_end[cand.n] = (score[j], j)
    if not cands or max(score) == float("-inf"):
        return []
    j = max(range(len(cands)), key=lambda k: (score[k], -k))
    chain = []
    while j >= 0:
        chain.append(cands[j])
        j = prev[j]
    return chain[::-1]


def _valid(chain: list[_Candidate]) -> bool:
    return (len(chain) >= MIN_COURT_PARAS and chain[0].n in (1, 2)
            and len(chain) / chain[-1].n >= MIN_COVERAGE)


def _court_chains(cands: list[_Candidate]) -> list[list[_Candidate]]:
    """One validated chain per opinion. The text is cut at each "1." that follows a judge's name;
    each piece is chained on its own, so a second opinion's paras never continue the first's."""
    cuts = [c.boundary for c in cands if c.n == 1 and c.judge_signal]
    cuts = sorted(set([0] + cuts))
    chains = []
    for k, cut in enumerate(cuts):
        stop = cuts[k + 1] if k + 1 < len(cuts) else float("inf")
        piece = [c for c in cands if cut <= c.boundary < stop]
        chain = _best_chain(piece)
        if _valid(chain):
            chains.append(chain)
    # A cut with no valid chain of its own leaves its text to the opinion before it.
    return chains


# --- parts -------------------------------------------------------------------------------------


def _part_bounds(raw: str, lines: list[Line], end: int) -> list[int]:
    """Start offsets of generated parts in raw[:end]: a short line ending a sentence, followed by a
    capital, ends a part; then parts under PART_MIN_CHARS are merged and parts over PART_MAX_CHARS
    split at a sentence end."""
    visible = [(i, l) for i, l in enumerate(lines)
               if l.start < end and not l.hidden and raw[l.content_from:l.content_to].strip()]
    if not visible:
        return [0]
    lengths = sorted(l.content_to - l.content_from for _, l in visible)
    median = lengths[len(lengths) // 2]
    bounds = [0]
    for (_, line), (_, nxt) in zip(visible, visible[1:]):
        text = raw[line.content_from:line.content_to].rstrip()
        following = raw[nxt.content_from:nxt.content_to].lstrip()
        if (len(text) < SHORT_LINE_RATIO * median and _TERMINAL.search(text)
                and following[:1] and (following[0].isupper() or following[0] in "\"(“")):
            bounds.append(nxt.start)
    bounds.append(end)
    merged = [bounds[0]]
    for b in bounds[1:-1]:
        if b - merged[-1] >= PART_MIN_CHARS:
            merged.append(b)
    if len(merged) > 1 and end - merged[-1] < PART_MIN_CHARS:
        merged.pop()
    result = []
    for k, start in enumerate(merged):
        stop = merged[k + 1] if k + 1 < len(merged) else end
        result.append(start)
        while stop - start > PART_MAX_CHARS:
            cut = _sentence_cut(raw, start + PART_TARGET_CHARS, stop - PART_MIN_CHARS)
            if cut is None:
                break
            result.append(cut)
            start = cut
    return result


def _sentence_cut(raw: str, at_least: int, at_most: int) -> int | None:
    for match in _SENTENCE_END.finditer(raw, at_least, max(at_least, at_most)):
        word = re.search(r"([A-Za-z'.]+)[.?!][\"'”’]?\s*$", raw[max(0, match.start() - 20):match.start() + 1])
        token = word.group(1).lower().strip(".") if word else ""
        if len(token) <= 1 or token in _ABBREVIATIONS:
            continue
        return match.end()
    return None


# --- text from the next report ------------------------------------------------------------------

# A law-report PDF slice can run on into the next case: its cause title, date, bench and
# headnote follow this judgment's last line. Detected as: an outcome or agent line, then within
# OTHER_REPORT_GAP lines a line that is only "v." (the cause title), then within OTHER_REPORT_REACH
# lines a date or a bench line; and the parties are not this record's own title.
OTHER_REPORT_GAP = 4
OTHER_REPORT_REACH = 6
_END_LINE = re.compile(
    r"(?i)(?:\b(?:appeals?|petitions?|writ\s+petitions?|references?|applications?|matters?)\s+"
    r"(?:is\s+|are\s+|stands?\s+)?(?:partly\s+|accordingly\s+)?"
    r"(?:dismissed|allowed|disposed\s+of|answered|rejected|accepted)\b"
    r"|^\s*(?:agents?|advocates?|counsel)\s+for\s+the\b"
    r"|\bwill\s+be\s+released\b)")
_VERSUS_LINE = re.compile(r"^\s*(?:[A-Z]\s+)?(?:v|vs|versus)\s*\.?\s*$", re.I)
_DATE_LINE = re.compile(
    r"^\s*(?:\d{4}\s+)?(?:jan|feb|mar|apr|may|june?|july?|aug|sept?|oct|nov|dec)[a-z]*\.?,?\s+"
    r"(?:\d{1,2}|[Il])\b[.,]?\s*(?:,?\s*\d{4})?\s*$", re.I)
_BENCH = re.compile(r"[\[(][^\]\)]{3,200}?\bJ[JIl]\s?\.?\s*[\]\)]", re.S)


# Words many cause titles share; they do not tell one case from another.
_GENERIC_PARTY_WORDS = frozenset(
    "UNION INDIA PRADESH UTTAR MADHYA ANDHRA HARYANA PUNJAB RAJASTHAN MAHARASHTRA KARNATAKA KERALA "
    "GUJARAT BIHAR ORISSA ODISHA ASSAM BENGAL WEST TAMIL NADU DELHI ADMINISTRATION JHARKHAND "
    "UTTARAKHAND HIMACHAL JAMMU KASHMIR GOVERNMENT OTHERS ANOTHER THROUGH REPRESENTED INSPECTOR "
    "POLICE CENTRAL BUREAU INVESTIGATION SINGH KUMAR".split())


def _other_report_start(raw: str, lines: list[Line], title: str) -> int | None:
    """Raw offset where text from another law report begins, or None (see above)."""
    words = _title_words(title) - _GENERIC_PARTY_WORDS
    texts = [raw[l.content_from:l.content_to] for l in lines]
    for i, text in enumerate(texts):
        if not _VERSUS_LINE.match(text) or lines[i].hidden:
            continue
        before = range(max(0, i - OTHER_REPORT_GAP - 1), i)
        ends = [k for k in before if _END_LINE.search(texts[k])]
        if not ends:
            continue
        after = "\n".join(texts[i + 1:i + 1 + OTHER_REPORT_REACH])
        if not (_BENCH.search(after) or any(_DATE_LINE.match(t) for t in texts[i + 1:i + 1 + OTHER_REPORT_REACH])):
            continue
        parties = " ".join(texts[ends[-1] + 1:i] + texts[i + 1:i + 3])
        if words and _shares_title_word(parties, words):
            continue  # this record's own cause title: not another report
        start = ends[-1] + 1
        while start < i and _END_LINE.search(texts[start]):
            start += 1
        return lines[start].start
    return None


# --- split ------------------------------------------------------------------------------------


def split_judgment(record: dict[str, Any]) -> SplitJudgment:
    """Paragraphs of a corpus v2 judgment record (needs doc_id, full_text; title for headers)."""
    raw = record.get("full_text") or ""
    doc_id = record.get("doc_id") or ""
    lines, strips = _lines(raw)
    markers, hidden = _mark_pages(raw, lines, doc_id, record.get("title") or "")
    line_starts = [l.start for l in lines]
    pages = page_range_of(doc_id)
    other_from = _other_report_start(raw, lines, record.get("title") or "")
    end = other_from if other_from is not None else len(raw)  # this judgment's own text

    chains = _court_chains([c for c in _candidates(raw, lines) if c.boundary < end])
    blocks: list[tuple[int, dict[str, Any]]] = []  # (raw start, fields)
    if chains:
        many = len(chains) > 1
        for o, chain in enumerate(chains, start=1):
            prefix = f"op{o}-" if many and o > 1 else ""
            first = chain[0]
            intro_start = 0 if o == 1 else None
            if o > 1:
                judge = [i for i in range(max(0, first.line - 3), first.line)
                         if not lines[i].hidden and _JUDGE_LINE.match(raw[lines[i].content_from:lines[i].content_to])]
                if judge:
                    intro_start = lines[judge[0]].start
                else:  # same line: "stand dismissed. T. S. THAKUR, J. 1. I have had ..."
                    line = lines[first.line]
                    name = _JUDGE_NAME_TAIL.search(raw, line.content_from, first.boundary)
                    if name:
                        intro_start = name.start(1)
            if intro_start is not None and intro_start < first.boundary:
                blocks.append((intro_start, dict(key=f"{prefix}intro", kind="intro", n=None, n_to=None,
                                                 opinion=o, label="")))
            for k, cand in enumerate(chain):
                n_to = chain[k + 1].n - 1 if k + 1 < len(chain) else cand.n
                label = f"para {cand.n}" if n_to == cand.n else f"paras {cand.n}–{n_to}"
                blocks.append((cand.boundary, dict(key=f"{prefix}para-{cand.n}", kind="court", n=cand.n,
                                                   n_to=n_to, opinion=o, label=label)))
        numbering = "court"
    else:
        for k, start in enumerate(_part_bounds(raw, lines, end), start=1):
            blocks.append((start, dict(key=f"part-{k}", kind="part", n=k, n_to=k, opinion=1, label=f"part {k}")))
        numbering = "parts"
    if other_from is not None:
        # Shown after a divider; no number, no pinpoint (see _other_report_start).
        blocks.append((other_from, dict(key="other-report", kind="other_report", n=None, n_to=None,
                                        opinion=0, label="")))

    blocks.sort(key=lambda b: b[0])
    paragraphs = []
    for k, (start, fields_) in enumerate(blocks):
        stop = blocks[k + 1][0] if k + 1 < len(blocks) else len(raw)
        if k == 0:
            start = 0  # nothing before the first block is dropped
        text, offsets = _display(raw, lines, line_starts, start, stop)
        if not text and fields_["kind"] == "intro":
            if paragraphs:  # nothing to show: the block before takes its (hidden) range
                paragraphs[-1].raw_to = stop
            continue
        if markers and pages:
            low, high = _page_span(start, markers, *pages)
        else:
            low = high = None
        paragraphs.append(Paragraph(page_from=low, page_to=high, raw_from=start, raw_to=stop,
                                    text=text, offsets=offsets, **fields_))
    # An empty intro dropped above leaves a gap; the next block takes the text from 0.
    if paragraphs and paragraphs[0].raw_from != 0:
        first = paragraphs[0]
        first.raw_from = 0
        first.text, first.offsets = _display(raw, lines, line_starts, 0, first.raw_to)
    return SplitJudgment(doc_id=doc_id, numbering=numbering, opinions=max(1, len(chains)),
                         first_number=chains[0][0].n if chains else None, other_report_from=other_from,
                         paragraphs=paragraphs, page_markers=markers, hidden_lines=hidden,
                         margin_lines=strips, page_range=pages)


# --- locating chunks and excerpts --------------------------------------------------------------


def normalise_with_offsets(raw: str) -> tuple[str, list[int]]:
    """``" ".join(raw.split())`` (how chunks were made) plus, per character, its raw offset
    (a joining space maps to the start of the whitespace it replaces)."""
    parts: list[str] = []
    offsets: list[int] = []
    for match in re.finditer(r"\S+", raw):
        if parts:
            parts.append(" ")
            offsets.append(match.start() - 1)
        parts.append(match.group())
        offsets.extend(range(match.start(), match.end()))
    return "".join(parts), offsets


def _clean_excerpt(text: str) -> str:
    text = " ".join((text or "").split())
    for mark in ("…", "..."):
        text = text.removeprefix(mark).removesuffix(mark)
    return text.strip()


def locate_text(raw: str, text: str, normalised: tuple[str, list[int]] | None = None,
                within: tuple[int, int] | None = None, start_hint: int = 0) -> tuple[int, int] | None:
    """Raw (from, to) of ``text`` (a chunk, or an excerpt with "..." padding) in the judgment,
    matched on normalised whitespace. ``within`` limits the search to a raw range (the chunk an
    excerpt came from); ``start_hint`` is a normalised offset to search from first."""
    needle = _clean_excerpt(text)
    if not needle:
        return None
    norm, offsets = normalised or normalise_with_offsets(raw)
    lo, hi = 0, len(norm)
    if within is not None:
        lo = bisect.bisect_left(offsets, within[0])
        hi = bisect.bisect_left(offsets, within[1])
    index = norm.find(needle, max(lo, start_hint), hi)
    if index < 0 and start_hint > lo:
        index = norm.find(needle, lo, hi)
    if index < 0:
        return None
    return offsets[index], offsets[index + len(needle) - 1] + 1


def paragraphs_for(split: SplitJudgment, raw_from: int, raw_to: int) -> list[Paragraph]:
    """The paragraphs that overlap raw[raw_from:raw_to], in order."""
    return [p for p in split.paragraphs if p.raw_from < raw_to and raw_from < p.raw_to]


def display_ranges(split: SplitJudgment, raw_from: int, raw_to: int) -> list[dict[str, Any]]:
    """Per overlapping paragraph, the display-text range {key, from, to} covering the raw range."""
    ranges = []
    for p in paragraphs_for(split, raw_from, raw_to):
        a = bisect.bisect_left(p.offsets, raw_from)
        b = bisect.bisect_left(p.offsets, raw_to)
        if a < b:
            ranges.append({"key": p.key, "from": a, "to": b})
    return ranges


# --- pinpoints ---------------------------------------------------------------------------------


# A part or intro's page goes into its pinpoint only when it spans at most this many pages.
PINPOINT_MAX_PAGES = 2


def pinpoint(citation: str, paragraph: Paragraph, opinions: int = 1) -> str | None:
    """"[1983] 2 S.C.R. 690, para 12" for the court's numbers ("paras 8-9" where OCR lost one,
    "opinion 2, para 3" in a judgment with separate opinions); "[1952] 1 S.C.R. 567, at 571" for
    a generated part or intro when its page is known ("at 571-572" when it spans two pages);
    otherwise the citation alone, also when the page is only known as a wider range (the page
    headers are missing there, so "at 690-698" would say little). The reader shows a page on the
    same rule. None for text from another report: it is not this judgment."""
    citation = (citation or "").strip()
    if paragraph.kind == "other_report":
        return None
    if paragraph.kind == "court":
        opinion = f"opinion {paragraph.opinion}, " if opinions > 1 else ""
        return f"{citation}, {opinion}{paragraph.label}"
    if paragraph.page_from is not None:
        page_to = paragraph.page_to if paragraph.page_to is not None else paragraph.page_from
        span = page_to - paragraph.page_from + 1
        if span == 1:
            return f"{citation}, at {paragraph.page_from}"
        if span <= PINPOINT_MAX_PAGES:
            return f"{citation}, at {paragraph.page_from}–{page_to}"
    return citation


# --- GET /judgments/read -----------------------------------------------------------------------

router = APIRouter()

ATTRIBUTION = "Source: Dattam Labs / AWS Open Data, CC-BY-4.0"
# Same bound as an /ask question (qa.QUESTION_MAX_CHARS); claim excerpts are at most ~400 chars.
EXCERPT_MAX_CHARS = 2000
NOT_V2 = "The judgment reader covers the Supreme Court collection (corpus v2) only."
GIVE_ONE = "Give either doc_id or case, not both."


def _judgments_path() -> Path:
    return config.corpus_paths().judgments


def _record_by_doc_id(doc_id: str) -> dict[str, Any] | None:
    import documents  # the app's loader (lazy: documents imports qa, which needs Gemini settings)

    return next((r for r in documents._load_judgments_index().values() if r.get("doc_id") == doc_id), None)


def _record_by_case(case_name: str) -> dict[str, Any] | None:
    import documents

    return documents.find_judgment_by_case_name(case_name.strip())


@lru_cache(maxsize=64)
def _parsed(judgments_path: str, doc_id: str) -> tuple[dict[str, Any], SplitJudgment, tuple[str, list[int]]]:
    """The record, its paragraphs and its normalised text, once per judgment per process."""
    record = _record_by_doc_id(doc_id)
    if record is None:
        raise KeyError(doc_id)
    return record, split_judgment(record), normalise_with_offsets(record.get("full_text") or "")


@lru_cache(maxsize=1)
def _chunk_texts(chunks_path: str) -> dict[str, tuple[str, str]]:
    """chunk_id -> (doc_id, text) for the active corpus's chunk file (read-only)."""
    from corpus.v2_records import read_chunks

    return {c["chunk_id"]: (c["doc_id"], c["text"]) for c in read_chunks(Path(chunks_path))}


# --- from_other_report: a display-only flag on /search results and /ask source_details ----------

# A chunk is "from another case" when at least this share of its text lies in the other_report
# block. On corpus v2: 10 chunks (2001_3_409_423_c004-c011, S_2003_3_528_537_c006 at 94%,
# 1960_3_427_431_c002 at 55%); 4 more only touch it (7-42%) and stay False; the reader still says
# when a highlight reaches into that text.
OTHER_REPORT_SHARE = 0.5
_CHUNK_ID = re.compile(r"^(?P<doc>[A-Za-z0-9_]+)_c\d{3,}$")
_in_other_report: dict[tuple[str, str], bool] = {}


def doc_id_of(chunk_id: str | None) -> str | None:
    """"2001_3_409_423_c004" -> "2001_3_409_423"; None for anything else."""
    match = _CHUNK_ID.match(chunk_id or "")
    return match.group("doc") if match else None


@lru_cache(maxsize=None)
def _other_report_from(judgments_path: str, doc_id: str) -> int | None:
    """Where the next report's text starts in this judgment, or None (about 3 ms a judgment; only
    the few with such text are then split)."""
    record = _record_by_doc_id(doc_id)
    if record is None:
        return None
    raw = record.get("full_text") or ""
    lines, _ = _lines(raw)
    return _other_report_start(raw, lines, record.get("title") or "")


def from_other_report(chunk_id: str | None, chunk_text: str | None) -> bool:
    """True when this retrieved chunk is mostly text from the next case in the law report (see
    OTHER_REPORT_SHARE). Display only: never part of a prompt, cache key or claim label. False on
    corpus v1, for an unknown chunk, or when the corpus cannot be read."""
    doc_id = doc_id_of(chunk_id)
    if not doc_id or not chunk_text:
        return False
    try:
        if config.corpus_paths().version != "v2":
            return False
        path = str(_judgments_path())
        if _other_report_from(path, doc_id) is None:
            return False
        key = (path, chunk_id)
        if key not in _in_other_report:
            record, split, normalised = _parsed(path, doc_id)  # the cached split
            start = split.other_report_from
            span = locate_text(record.get("full_text") or "", chunk_text, normalised)
            inside = bool(span and start is not None and span[1] > start
                          and (span[1] - max(span[0], start)) / max(span[1] - span[0], 1) >= OTHER_REPORT_SHARE)
            _in_other_report[key] = inside
        return _in_other_report[key]
    except (OSError, KeyError, ValueError):
        return False


def _highlight(record: dict[str, Any], split: SplitJudgment, normalised: tuple[str, list[int]],
               chunk_id: str | None, excerpt: str | None) -> dict[str, Any]:
    """Where a chunk (or a claim excerpt inside it, or an excerpt alone) is in the judgment."""
    raw = record.get("full_text") or ""
    chunk_range, reason = None, None
    if chunk_id:
        entry = _chunk_texts(str(config.corpus_paths().chunks)).get(chunk_id)
        if entry is None:
            reason = "chunk_not_found"
        elif entry[0] != record.get("doc_id"):
            reason = "chunk_not_in_this_judgment"
        else:
            chunk_range = locate_text(raw, entry[1], normalised)
            reason = None if chunk_range else "text_not_found"
    found, source = chunk_range, "chunk" if chunk_range else None
    if excerpt:
        hit = locate_text(raw, excerpt, normalised, within=chunk_range) if chunk_range else None
        hit = hit or locate_text(raw, excerpt, normalised)
        if hit:
            found, source, reason = hit, "excerpt", None
        elif found is None:
            reason = reason or "text_not_found"
    if found is None:
        return {"found": False, "source": None, "reason": reason, "ranges": [], "first_key": None,
                "in_other_report": False, "only_other_report": False}
    ranges = display_ranges(split, *found)
    kinds = {p.key: p.kind for p in split.paragraphs}
    other = [kinds[r["key"]] == "other_report" for r in ranges]
    return {"found": bool(ranges), "source": source, "reason": None if ranges else "text_not_found",
            "ranges": ranges, "first_key": ranges[0]["key"] if ranges else None,
            "in_other_report": any(other), "only_other_report": bool(other) and all(other)}


def reader_payload(record: dict[str, Any], split: SplitJudgment) -> dict[str, Any]:
    """The read response without a highlight (also what exports are built from)."""
    from decision_year import decision_year
    from mapping import bns_equivalents

    ipc = list(record.get("ipc_sections") or [])
    citation = record.get("citation") or ""
    return {
        "splitter_version": split.splitter_version,
        "doc_id": record.get("doc_id"),
        "case_name": record.get("case_name"),
        "title": record.get("title"),
        "citation": citation,
        "year": decision_year(record),
        "court": record.get("court") or "",
        "ipc_sections": ipc,
        "bns_sections": list(record.get("bns_sections") or []),
        "bns_equivalents": bns_equivalents(ipc),
        "headnote": record.get("headnote") or "",
        "numbering": split.numbering,
        "opinions": split.opinions,
        # False: the court numbers its paragraphs but "1." is not in this text (para 1 is in the
        # opening block, which has no "para 1" pinpoint). None for judgments without numbering.
        "para_1_marked": (split.first_number == 1) if split.numbering == "court" else None,
        "has_other_report": split.other_report_from is not None,
        "page_range": list(split.page_range) if split.page_range else None,
        "paragraphs": [
            {"key": p.key, "kind": p.kind, "n": p.n, "n_to": p.n_to, "opinion": p.opinion, "label": p.label,
             "page_from": p.page_from, "page_to": p.page_to, "text": p.text,
             "pinpoint": pinpoint(citation, p, split.opinions)}
            for p in split.paragraphs
        ],
        "attribution": ATTRIBUTION,
    }


@router.get("/judgments/read")
def read_judgment(
    doc_id: str | None = Query(None, min_length=1, max_length=64),
    case: str | None = Query(None, min_length=1, max_length=500, description="case_name, for older links"),
    chunk_id: str | None = Query(None, min_length=1, max_length=80),
    excerpt: str | None = Query(None, min_length=1, max_length=EXCERPT_MAX_CHARS),
    user: CurrentUser = Depends(get_current_user),  # any signed-in role; no Gemini, so no Gemini limits
) -> dict[str, Any]:
    """The whole judgment as paragraphs, with an optional highlight from a chunk_id and/or a claim
    excerpt. Display only: the corpus is read through the app's loaders and never written."""
    if (doc_id is None) == (case is None):
        raise HTTPException(status_code=422, detail=GIVE_ONE)
    if config.corpus_paths().version != "v2":
        raise HTTPException(status_code=404, detail=NOT_V2)
    import documents

    if case is not None:
        record = _record_by_case(case)
        doc_id = record.get("doc_id") if record else None
    if not doc_id:
        raise HTTPException(status_code=404, detail=documents.NO_SUCH_JUDGMENT)
    try:
        record, split, normalised = _parsed(str(_judgments_path()), doc_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=documents.NO_SUCH_JUDGMENT) from None
    payload = reader_payload(record, split)
    payload["highlight"] = _highlight(record, split, normalised, chunk_id, excerpt) if (chunk_id or excerpt) else None
    return payload
