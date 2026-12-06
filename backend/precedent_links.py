"""Cites / cited by (feat/precedent-links): which judgments a corpus v2 judgment cites, and which
judgments in the collection cite it. No Gemini; the corpus is read through the app's loaders and
nothing is written to disk.

Detection (the court's text only: ``full_text``; the reporter's headnote is a separate field and is
never scanned, so a citation that appears only in the headnote is dropped):

- SCR citations: ``[1983] 2 S.C.R. 690``, ``(1983) 2 SCR 690``, ``1983 (2) SCR 690``, ``[1953] S.C.R. 94``
  (no volume), ``(1997) Supp. 4 S.C.R. 12``, mixed brackets from OCR (``(2015] 7 S.C.R. 36``), an optional
  pinpoint (``690, 695`` / ``690 at p. 695``). Only these can link to a judgment in the collection.
- AIR (``AIR 1957 SC 366``), SCC (``(1983) 2 SCC 690``, ``2010 (9) SCC 1``, ``1991 Supp (1) SCC 148``,
  ``(2024) SCC OnLine SC 12``) and Cri LJ (``1953 Cri LJ 129``, ``(1977) Cr.L.J. 950``): listed as
  outside our collection, never linked. Every pattern needs its reporter's name, so section numbers,
  years and paragraph numbers alone never match. Case names alone are not matched.
- Parallel citations of one case (joined only by ``:`` or ``=``, e.g. ``AIR 1965 SC 202 = 1964 (8) SCR
  133``) are one group: when one of them links, the others are not listed again.

Matching an SCR citation to a record (key: year, Supp, volume, page from the record's own citation
and doc_id page range): the record whose first page is the cited page; otherwise a record with
first < page < last (the last page may hold the next judgment's start). A pinpoint after a matched
first page may fall anywhere in the record's range. Without a volume the match must be unique in that
year. A judgment's own citation (its page headers) is ignored.

Text from the next law report (``judgment_reader``'s ``other_report_from``, 5 judgments): citations
in that text are ignored, and such a record is matched inside its range only before the page where
the other report starts (only by its first page when that page is unknown).
"""

from __future__ import annotations

import bisect
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path as PathParam

import config
import judgment_reader as jr
from auth import CurrentUser, get_current_user

logger = logging.getLogger("lexbridge.precedent_links")
router = APIRouter()

# --- parsing -----------------------------------------------------------------------------------

_SCR = r"S\s*\.?\s*C\s*\.?\s*R\b\.?"
_SUPP = r"Supp(?:l)?\b\.?"
_YEAR = r"(?:1[89]\d\d|20\d\d)"
_PAGE = r"(?P<page>\d{1,4})(?![\d/])"
# A pinpoint: "690, 695", "690 at p. 695", "690 at 695". Not the start of the next citation
# ("690, 1983 Cri LJ ...") and only a little after the first page (checked in _pinpoint).
_NEXT_REPORTER = r"\s*(?:[\[(]|A\.?\s*I\.?\s*R|S\.?\s*C\.?\s*[CR]|Cr|Supp)"
_PIN = rf"(?:\s*,\s*(?:at\s+)?(?:pp?\.\s*)?|\s+at\s+(?:pp?\.?\s*)?)(?P<pin>\d{{1,4}})(?![\d/])(?!{_NEXT_REPORTER})"

# OCR seen in the corpus, and tolerated only in these slots: a closing bracket read as "1", "J" or
# "j" ("[19611 3 S.C.R. 440", "[1962j Supp 3"), a volume "I" or "l" for 1 ("[1965] I S.C.R. 287").
# Years are never corrected ("[I 964]", "(19S3]" do not match).
_OPEN = r"[\[({]"
_CLOSE = r"(?:[\])}Jj]|1(?=\s*(?:\d|[Il]\b|Supp|S\s*\.?\s*C)))"
_VOL = r"(?:\d{1,2}|[Il](?=\s*[.)]?\s*(?:Supp|S\s*\.?\s*C)))"

SCR_BRACKETED = re.compile(
    rf"{_OPEN}\s*(?P<year>{_YEAR})\s*{_CLOSE}\s*(?:(?P<supp_a>{_SUPP})\s*)?"
    rf"(?:\(\s*(?P<vol_p>{_VOL})\s*\)|(?P<vol>{_VOL})\.?)?"
    rf"\s*(?:\(?(?P<supp_b>{_SUPP})\)?\s*)?{_SCR}[:]?\s*{_PAGE}(?:{_PIN})?",
    re.I,
)
SCR_PLAIN = re.compile(
    rf"(?<!\d)(?P<year>{_YEAR})\s*(?:(?P<supp_a>{_SUPP})\s*)?(?:\(\s*(?P<vol>{_VOL})\s*\)\s*|(?P<vol_p>{_VOL})\s+)?"
    rf"(?:(?P<supp_b>{_SUPP})\s*)?{_SCR}[:]?\s*{_PAGE}(?:{_PIN})?",
    re.I,
)
AIR = re.compile(
    rf"\bA\s*\.?\s*I\s*\.?\s*R\b\.?\s*[\[(]?\s*(?P<year>{_YEAR})\s*[\])]?\s*(?P<court>S\s*\.?\s*C\b\.?|[A-Z][A-Za-z]{{1,9}}\.?)"
    rf"\s*(?P<page>\d{{1,4}})(?![\d/])",
)
SCC = re.compile(
    rf"(?:[\[(]\s*(?P<year>{_YEAR})\s*[\])]|(?<![\d\[(])(?P<year2>{_YEAR}))\s*"
    rf"(?:(?P<supp>{_SUPP})\s*(?:\(\s*(?P<svol>\d{{1,2}})\s*\)\s*)?|\(\s*(?P<vol_p>\d{{1,2}})\s*\)\s*|(?P<vol>\d{{1,2}})\s+)?"
    rf"S\s*\.?\s*C\s*\.?\s*C\b\.?\s*(?:(?P<online>On\s*-?\s*line)\s*(?P<court>[A-Z][A-Za-z]{{1,9}})\s*|\(\s*Cri\s*\)\s*)?"
    rf"(?P<page>\d{{1,5}})(?![\d/])",
    re.I,
)
CRILJ = re.compile(
    rf"(?:[\[(]\s*(?P<year>{_YEAR})\s*[\])]|(?<![\d\[(])(?P<year2>{_YEAR}))\s*Cr(?:i|l)?\s*\.?\s*L\s*\.?\s*J\b\.?\s*"
    rf"(?P<page>\d{{1,5}})(?![\d/])",
    re.I,
)
# Max distance of a pinpoint after the first page (reports in the corpus run to about 150 pages).
PIN_MAX_AFTER = 300


@dataclass
class Citation:
    reporter: str  # "SCR" | "AIR" | "SCC" | "Cri LJ"
    year: int
    supp: bool
    volume: int | None
    page: int
    pinpoint: int | None
    start: int  # offsets in the scanned text
    end: int
    text: str
    text_norm: str = ""  # the normalised form for AIR / SCC / Cri LJ

    @property
    def normalised(self) -> str:
        if self.reporter == "SCR":
            vol = f"{self.volume} " if self.volume is not None else ""
            return f"[{self.year}] {'Supp. ' if self.supp else ''}{vol}S.C.R. {self.page}"
        return self.text_norm


def _pinpoint(match: re.Match, page: int) -> tuple[int | None, int]:
    """(pinpoint, end of the citation): a pinpoint only a little after the first page."""
    pin = match.group("pin")
    if pin and page < int(pin) <= page + PIN_MAX_AFTER:
        return int(pin), match.end()
    return None, match.end("page")


def _scr(match: re.Match) -> Citation:
    page = int(match.group("page"))
    pin, end = _pinpoint(match, page)
    vol = match.group("vol") or match.group("vol_p")
    vol = "1" if vol and not vol.isdigit() else vol  # OCR "I" / "l" (see _VOL)
    supp = bool(match.group("supp_a") or match.group("supp_b"))
    return Citation("SCR", int(match.group("year")), supp, int(vol) if vol else None, page, pin,
                    match.start(), end, match.string[match.start():end])


def _space(text: str) -> str:
    return " ".join(text.split())


# Each pattern runs only in windows around its reporter's name (a full scan of 481 judgments with
# the patterns above takes about 7 s). Each token starts with a literal letter (one pattern per case), which Python's re scans for
# quickly; a case-insensitive token is about 10x slower.
_TOKENS = {
    "SCR": [re.compile(rf"{s}[\s.]{{0,4}}[Cc][\s.]{{0,4}}[Rr]\b") for s in "Ss"],
    "AIR": [re.compile(r"A[\s.]{0,4}I[\s.]{0,4}R\b")],
    "SCC": [re.compile(rf"{s}[\s.]{{0,4}}[Cc][\s.]{{0,4}}[Cc]\b") for s in "Ss"],
    "CRILJ": [re.compile(rf"{c}[Rr][IiLl]?[\s.]{{0,4}}[Ll][\s.]{{0,4}}[Jj]\b") for c in "Cc"],
}
WINDOW_BEFORE = 40
WINDOW_AFTER = 40


def _near(pattern: re.Pattern, tokens: list[re.Pattern], text: str, before: int, after: int) -> list[re.Match]:
    matches: dict[int, re.Match] = {}
    for t in (t for token in tokens for t in token.finditer(text)):
        lo, hi = max(0, t.start() - before), min(len(text), t.end() + after)
        for m in pattern.finditer(text, lo, hi):
            # lookbehind sees before the window, lookahead stops at its end: match again in full
            m = pattern.match(text, m.start()) or m
            if m.start() <= t.start() < m.end() or t.start() <= m.start() < t.end():
                matches.setdefault(m.start(), m)
    return [matches[k] for k in sorted(matches)]


def parse_citations(text: str) -> list[Citation]:
    """Every SCR / AIR / SCC / Cri LJ citation in ``text``, in text order (no overlaps; SCR first)."""
    found: list[Citation] = []
    for pattern in (SCR_BRACKETED, SCR_PLAIN):
        found += [_scr(m) for m in _near(pattern, _TOKENS["SCR"], text, WINDOW_BEFORE, WINDOW_AFTER)]
    for m in _near(AIR, _TOKENS["AIR"], text, 0, WINDOW_AFTER):
        court = re.sub(r"[\s.]", "", m.group("court"))
        court = "SC" if court.upper() == "SC" else court
        found.append(Citation("AIR", int(m.group("year")), False, None, int(m.group("page")), None, m.start(), m.end(),
                              m.group(0), text_norm=f"AIR {m.group('year')} {court} {m.group('page')}"))
    for m in _near(SCC, _TOKENS["SCC"], text, WINDOW_BEFORE, WINDOW_AFTER):
        year = m.group("year") or m.group("year2")
        vol = m.group("vol") or m.group("vol_p") or m.group("svol")
        if m.group("online"):
            norm = f"{year} SCC OnLine {m.group('court')} {m.group('page')}"
        elif m.group("supp"):
            norm = f"({year}) Supp{f' ({vol})' if vol else ''} SCC {m.group('page')}"
        elif vol:
            norm = f"({year}) {vol} SCC {m.group('page')}"
        elif m.group("year"):
            norm = f"({year}) SCC {m.group('page')}"
        else:
            continue  # "1983 SCC 12" with no volume: too loose to be sure
        found.append(Citation("SCC", int(year), bool(m.group("supp")), int(vol) if vol else None, int(m.group("page")),
                              None, m.start(), m.end(), m.group(0), text_norm=norm))
    for m in _near(CRILJ, _TOKENS["CRILJ"], text, WINDOW_BEFORE, WINDOW_AFTER):
        year = m.group("year") or m.group("year2")
        found.append(Citation("Cri LJ", int(year), False, None, int(m.group("page")), None, m.start(), m.end(),
                              m.group(0), text_norm=f"{year} Cri LJ {m.group('page')}"))
    found.sort(key=lambda c: (c.start, c.reporter != "SCR"))
    kept: list[Citation] = []
    for c in found:
        if kept and c.start < kept[-1].end:
            continue  # overlaps an earlier (or SCR) match
        c.text = _space(c.text)
        kept.append(c)
    return kept


_PARALLEL_GAP = re.compile(r"^[\s\])]*[:=][\s\[(:=]*$")


def parallel_groups(text: str, citations: list[Citation]) -> list[list[Citation]]:
    """Adjacent citations joined only by ':' or '=' (with spaces and brackets) are one group."""
    groups: list[list[Citation]] = []
    for c in citations:
        if groups and len(text[groups[-1][-1].end:c.start]) <= 8 and _PARALLEL_GAP.match(text[groups[-1][-1].end:c.start]):
            groups[-1].append(c)
        else:
            groups.append([c])
    return groups


# --- the corpus side ---------------------------------------------------------------------------

_CITATION_KEY = re.compile(rf"^\[(?P<year>{_YEAR})\]\s*(?P<supp>SUPP\.?\s*)?(?P<vol>\d{{1,2}})\s*S\.C\.R\.\s*(?P<page>\d{{1,4}})$", re.I)


@dataclass
class Target:
    doc_id: str
    year: int
    supp: bool
    volume: int
    first: int
    last: int
    # exclusive bound for a page inside the range: ``last`` (it may hold the next judgment's start),
    # or the page where the next report's text starts; None (unknown) = only the first page matches.
    inner_end: int | None


def target_of(record: dict[str, Any], other_report_page: int | None = None, has_other_report: bool = False) -> Target | None:
    """The record's own SCR key: year, Supp and volume from its citation, pages from its doc_id."""
    match = _CITATION_KEY.match((record.get("citation") or "").strip())
    pages = jr.page_range_of(record.get("doc_id") or "")
    if not match or not pages:
        return None
    first, last = pages
    if has_other_report:
        inner_end = other_report_page  # None: unknown, so only the first page matches
    else:
        inner_end = last
    return Target(record["doc_id"], int(match.group("year")), bool(match.group("supp")), int(match.group("vol")),
                  first, last, inner_end)


class Matcher:
    def __init__(self, targets: list[Target]):
        self.by_volume: dict[tuple[int, bool, int], list[Target]] = {}
        self.by_doc = {t.doc_id: t for t in targets}
        for t in targets:
            self.by_volume.setdefault((t.year, t.supp, t.volume), []).append(t)

    def _in_volume(self, targets: list[Target], c: Citation) -> Target | None:
        for t in targets:
            if t.first == c.page:
                return t
        for t in targets:  # inside: first < page < end (the last page may hold the next judgment's start)
            if t.inner_end is not None and t.first < c.page < t.inner_end:
                return t
        return None

    def is_own(self, c: Citation, doc_id: str) -> bool:
        """A citation of the judgment's own report (its page headers, "[1990] 1 S.C.R. 15")."""
        t = self.by_doc.get(doc_id)
        return bool(t and c.reporter == "SCR" and c.year == t.year and c.supp == t.supp
                    and c.volume in (t.volume, None) and t.first <= c.page <= t.last)

    def match(self, c: Citation) -> Target | None:
        if c.reporter != "SCR":
            return None
        if c.volume is not None:
            return self._in_volume(self.by_volume.get((c.year, c.supp, c.volume), []), c)
        hits = {t.doc_id: t for (year, supp, _vol), ts in self.by_volume.items()
                if year == c.year and supp == c.supp for t in [self._in_volume(ts, c)] if t}
        return next(iter(hits.values())) if len(hits) == 1 else None

    def same_start_other_year(self, c: Citation) -> bool:
        """True when (Supp, volume, page) is a record's first page in another year (reported only)."""
        return any(t.first == c.page and supp == c.supp and vol == c.volume and year != c.year
                   for (year, supp, vol), ts in self.by_volume.items() for t in ts)


@dataclass
class Mention:
    offset: int  # raw offset in the citing judgment's full_text
    target: str | None  # doc_id in the collection, or None (outside)
    outside: tuple[str, ...] = ()  # normalised citations of the group, when outside
    reporter: str = ""


@dataclass
class LinkIndex:
    records: dict[str, dict[str, Any]]
    mentions: dict[str, list[Mention]]  # citing doc_id -> mentions in text order
    cited_by: dict[str, dict[str, list[int]]]  # target doc_id -> citing doc_id -> offsets
    build_seconds: float
    unmatched_scr: int = 0
    unmatched_same_start_other_year: int = 0
    para_starts: dict[str, list[tuple[int, str, str]]] = field(default_factory=dict)


# judgment_reader finds another report's text only after a line that is "v." / "vs" / "versus"
# alone (its _VERSUS_LINE, at most "X v." once margin letters are stripped: about 12 visible
# characters with them). A judgment with no such short line is never cut there, so the reader's
# check (about 24 ms a judgment, 11 s for the collection) runs only on the others.
_SHORT_VERSUS = re.compile(r"(?<![A-Za-z])(?:v|vs|versus)(?![A-Za-z])", re.I)
SHORT_LINE_VISIBLE = 16


def may_have_other_report(raw: str) -> bool:
    return any(len("".join(line.split())) <= SHORT_LINE_VISIBLE and _SHORT_VERSUS.search(line)
               for line in raw.split("\n"))


def _other_report_from(path: str, record: dict[str, Any]) -> int | None:
    if not may_have_other_report(record.get("full_text") or ""):
        return None
    return jr._other_report_from(path, record["doc_id"])


def _other_report_page(path: str, doc_id: str) -> int | None:
    _record, split, _norm = jr._parsed(path, doc_id)
    block = next((p for p in split.paragraphs if p.kind == "other_report"), None)
    return block.page_from if block else None


def mentions_in(text: str, own: str, matcher: Matcher, stats: dict[str, int] | None = None) -> list[Mention]:
    """The mentions in one judgment's own text (already cut before any other report's text)."""
    out: list[Mention] = []
    for group in parallel_groups(text, parse_citations(text)):
        if any(matcher.is_own(c, own) for c in group):
            continue  # its own citation (a page header, or a parallel of one)
        linked = [(c, matcher.match(c)) for c in group]
        targets = [(c, t) for c, t in linked if t is not None]
        if targets:
            c, t = targets[0]
            out.append(Mention(c.start, t.doc_id))
            continue
        if stats is not None:
            for c in group:
                if c.reporter == "SCR":
                    stats["unmatched_scr"] += 1
                    stats["same_start_other_year"] += matcher.same_start_other_year(c)
        out.append(Mention(group[0].start, None, tuple(dict.fromkeys(c.normalised for c in group)), group[0].reporter))
    return out


def build_index(path: str) -> LinkIndex:
    """Every mention in the collection (one regex pass per judgment; the 5 judgments with another
    report's text are split to find where it starts)."""
    import documents

    began = time.perf_counter()
    records = {r["doc_id"]: r for r in documents._load_judgments_index().values() if r.get("doc_id")}
    other_from = {d: _other_report_from(path, r) for d, r in records.items()}
    targets = [t for d, r in records.items()
               for t in [target_of(r, _other_report_page(path, d) if other_from[d] is not None else None,
                                   other_from[d] is not None)] if t]
    matcher = Matcher(targets)
    stats = {"unmatched_scr": 0, "same_start_other_year": 0}
    mentions: dict[str, list[Mention]] = {}
    cited_by: dict[str, dict[str, list[int]]] = {}
    for doc_id, record in records.items():
        raw = record.get("full_text") or ""
        own_text = raw[:other_from[doc_id]] if other_from[doc_id] is not None else raw
        found = mentions_in(own_text, doc_id, matcher, stats)
        mentions[doc_id] = found
        for m in found:
            if m.target:
                cited_by.setdefault(m.target, {}).setdefault(doc_id, []).append(m.offset)
    seconds = time.perf_counter() - began
    logger.info("precedent links index: %d judgments in %.2fs", len(records), seconds)
    return LinkIndex(records, mentions, cited_by, seconds, stats["unmatched_scr"], stats["same_start_other_year"])


_lock = threading.Lock()
_indexes: dict[str, LinkIndex] = {}


def get_index() -> LinkIndex:
    """The index for the active corpus, built on first use and kept for the process."""
    path = str(config.corpus_paths().judgments)
    with _lock:
        if path not in _indexes:
            _indexes[path] = build_index(path)
        return _indexes[path]


def clear_cache() -> None:
    with _lock:
        _indexes.clear()


# --- paragraphs --------------------------------------------------------------------------------


def _block_label(p: jr.Paragraph, opinions: int) -> str:
    if p.kind == "intro":
        return "opening" if p.opinion <= 1 or opinions <= 1 else f"opinion {p.opinion}, opening"
    if opinions > 1 and p.opinion > 1 and p.kind == "court":
        return f"opinion {p.opinion}, {p.label}"
    return p.label


def _blocks(index: LinkIndex, path: str, doc_id: str) -> list[tuple[int, str, str]]:
    """(raw_from, key, label) per block, kept for the process (the split itself is cached by the reader)."""
    if doc_id not in index.para_starts:
        _record, split, _norm = jr._parsed(path, doc_id)
        index.para_starts[doc_id] = [(p.raw_from, p.key, _block_label(p, split.opinions)) for p in split.paragraphs]
    return index.para_starts[doc_id]


def _places(index: LinkIndex, path: str, doc_id: str, offsets: list[int]) -> list[dict[str, str]]:
    blocks = _blocks(index, path, doc_id)
    starts = [b[0] for b in blocks]
    out: dict[str, dict[str, str]] = {}
    for offset in sorted(offsets):
        i = max(0, bisect.bisect_right(starts, offset) - 1)
        _start, key, label = blocks[i]
        out.setdefault(key, {"key": key, "label": label})
    return list(out.values())


# --- route -------------------------------------------------------------------------------------


def _entry(index: LinkIndex, doc_id: str) -> dict[str, Any]:
    from decision_year import decision_year

    record = index.records[doc_id]
    return {"doc_id": doc_id, "citation": record.get("citation") or "", "title": record.get("title") or "",
            "year": decision_year(record)}


def links_payload(doc_id: str) -> dict[str, Any]:
    index = get_index()
    if doc_id not in index.records:
        raise KeyError(doc_id)
    path = str(config.corpus_paths().judgments)
    in_corpus: dict[str, list[int]] = {}
    outside: list[dict[str, Any]] = []
    for m in index.mentions[doc_id]:
        if m.target:
            in_corpus.setdefault(m.target, []).append(m.offset)
            continue
        same = next((o for o in outside if set(o["_all"]) & set(m.outside)), None)
        if same is None:
            outside.append({"citation": m.outside[0], "reporter": m.reporter, "_all": list(m.outside), "_offsets": [m.offset]})
        else:
            same["_all"] += [c for c in m.outside if c not in same["_all"]]
            same["_offsets"].append(m.offset)
    cites = [{**_entry(index, t), "paragraphs": _places(index, path, doc_id, offs)} for t, offs in in_corpus.items()]
    outside_out = [{"citation": o["citation"], "parallel": o["_all"][1:], "reporter": o["reporter"],
                    "paragraphs": _places(index, path, doc_id, o["_offsets"])} for o in outside]
    citing = index.cited_by.get(doc_id, {})
    cited_by = [{**_entry(index, d), "paragraphs": _places(index, path, d, offs)} for d, offs in citing.items()]
    cited_by.sort(key=lambda e: (e["year"] or 0, e["doc_id"]))
    return {
        "doc_id": doc_id,
        "cites": {"in_corpus": cites, "outside": outside_out},
        "cited_by": cited_by,
        "counts": {"cites_in_corpus": len(cites), "cites_outside": len(outside_out), "cited_by": len(cited_by)},
        "source": "court_text",  # the headnote is never scanned
    }


@router.get("/judgments/{doc_id}/links")
def judgment_links(
    doc_id: str = PathParam(..., min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_]+$"),
    user: CurrentUser = Depends(get_current_user),  # any signed-in role; no Gemini
) -> dict[str, Any]:
    """Judgments this one cites (in the collection, and outside it) and judgments that cite it."""
    import documents

    if config.corpus_paths().version != "v2":
        raise HTTPException(status_code=404, detail=jr.NOT_V2)
    try:
        return links_payload(doc_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=documents.NO_SUCH_JUDGMENT) from None


def warm_in_background() -> None:
    """Build the index for the active corpus in a daemon thread (main.py, at startup); a request
    that comes first waits for it on the lock. Never raises: a failure is logged and the first
    request builds again."""
    def build() -> None:
        try:
            if config.corpus_paths().version == "v2":
                get_index()
        except Exception:  # noqa: BLE001 - startup must not fail on this
            logger.exception("precedent links index could not be built at startup")

    threading.Thread(target=build, name="precedent-links-index", daemon=True).start()
