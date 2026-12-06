"""Charge-sheet section checker: find every IPC / BNS section reference in a pasted text (an FIR,
charge sheet or notes) and say what each maps to, whether its number means something else in the
other code, and any legal-status note. No Gemini; read-only over the mapping loaders.

Detected (the regex style is copied from query_translation.py, which is not imported or changed):

    "Section 302 IPC", "u/s 302/34 IPC", "Ss. 302, 307 and 34 of the IPC",
    "BNS s. 103(1)", "103(1) read with 3(5) BNS", "s. 101 of the Bharatiya Nyaya Sanhita, 2023",
    "Section 302 of the Indian Penal Code, 1860"

A section word with no code ("Section 302", "u/s 302") is reported as code "unstated" with both
meanings, never guessed. A list ending in another Act (CrPC, BNSS, BSA, NDPS, Arms Act, "... Act")
is reported as code "other" and not mapped. Bare numbers with neither a section word nor a code
(years, "[1983] 2 S.C.R. 690") are never read as sections.
"""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

import mapping
import mapping_detail
import section_texts
from auth import CurrentUser, get_current_user

MAX_CHARS = 20_000
MAX_RANGE = 20
FILE_SUFFIXES = (".txt", ".pdf")

# --- patterns ---------------------------------------------------------------------------------

def _abbr(*letters: str) -> str:
    """An abbreviation, either undotted ("IPC") or fully dotted ("I.P.C.", spaces allowed after the
    dots). Only the fully dotted form owns its final dot, so a sentence's full stop after "IPC." is
    never part of the match; a longer word or abbreviation ("BNSS", "B.N.S.S.") is refused."""
    dotted = r"\.\s?".join(letters) + r"\.?"
    return rf"(?:{dotted}|{''.join(letters)})(?!\.?[A-Za-z])"


_IPC = rf"(?<![A-Za-z.])(?:{_abbr('I', 'P', 'C')}|Indian\s+Penal\s+Code(?:\s*,?\s*1860)?)"
# "BNS" but never "BNSS" (the procedure code): the letter after S is refused.
_BNS = rf"(?<![A-Za-z.])(?:{_abbr('B', 'N', 'S')}|Bharatiya\s+Nyaya\s+Sanhita(?:\s*,?\s*2023)?)"
_OTHER_NAMED = (
    ("CrPC", rf"{_abbr('Cr', 'P', 'C')}|Code\s+of\s+Criminal\s+Procedure(?:\s*,?\s*1973)?"),
    ("BNSS", rf"{_abbr('B', 'N', 'S', 'S')}|Bharatiya\s+Nagarik\s+Suraksha\s+Sanhita(?:\s*,?\s*2023)?"),
    ("BSA", rf"{_abbr('B', 'S', 'A')}|Bharatiya\s+Sakshya\s+Adhiniyam(?:\s*,?\s*2023)?"),
    ("CPC", rf"{_abbr('C', 'P', 'C')}|Code\s+of\s+Civil\s+Procedure(?:\s*,?\s*1908)?"),
    ("NDPS Act", rf"{_abbr('N', 'D', 'P', 'S')}(?:\s+Act(?:\s*,?\s*1985)?(?![A-Za-z]))?"
                 r"|Narcotic\s+Drugs\s+and\s+Psychotropic\s+Substances\s+Act(?:\s*,?\s*1985)?"),
)
# Any other "... Act": capitalised words (small joining words allowed between them), then "Act".
_WORD = r"[A-Z][A-Za-z/&.'()-]*"
_GENERIC_ACT = rf"(?-i:{_WORD}(?:\s+(?:of|and|for|the|to|on|against|from|{_WORD})){{0,8}}\s+Act)(?:\s*,?\s*\d{{4}})?"
_OTHER = r"(?<![A-Za-z.])(?:" + "|".join(p for _n, p in _OTHER_NAMED) + rf"|{_GENERIC_ACT})"


def _code(g: str) -> str:
    return rf"(?:(?P<{g}_ipc>{_IPC})|(?P<{g}_bns>{_BNS})|(?P<{g}_other>{_OTHER}))"


_ANY_CODE = rf"(?:{_IPC}|{_BNS}|{_OTHER})"

_SEC = r"(?<![A-Za-z])(?:u/ss?\.?|Sections?|Secs?\.?|Ss?\.|s/s)"
# 302, 304A, 304-B, 103(1), 3(5), 8(2)(a). Never 4 digits (years), never followed by a digit or "(".
_NUM = r"\d{1,3}(?:-?[A-Z]{1,2}(?![A-Za-z]))?(?:\(\d{1,2}\))?(?:\([a-z]{1,3}\))?(?![\d(])"
_SEP = r"(?:\s*,\s*(?:(?:and|or)\s+)?|\s+(?:and|or|read\s+with|r/w)\s+|\s*[&/]\s*)"
_TO = r"\s+to\s+"
_OF = r"\s*,?\s*(?:of\s+(?:the\s+)?)?"
_LIST_SEC = rf"{_SEC}\s*{_NUM}(?:{_SEP}(?:{_SEC}\s*)?{_NUM}|{_TO}{_NUM})*"
_LIST_BARE = rf"(?<![\w(./\]-]){_NUM}(?:(?:{_SEP}|{_TO}){_NUM})*"
# After the code: a later number that is itself followed by a code belongs to that code
# ("IPC 302 and 25 Arms Act"), so it ends the list.
_NOT_BEFORE_CODE = rf"(?!{_OF}{_ANY_CODE})"
_LIST_AFTER_CODE = rf"(?:{_SEC}\s*)?{_NUM}(?:(?:{_SEP}(?:{_SEC}\s*)?|{_TO}){_NUM}{_NOT_BEFORE_CODE})*"

REFERENCE = re.compile(
    rf"(?P<list_a>{_LIST_SEC}|{_LIST_BARE}){_OF}{_code('a')}"
    rf"|(?P<b_code>(?:{_IPC})|(?:{_BNS}))\s*(?P<list_b>{_LIST_AFTER_CODE})"
    rf"|(?P<list_c>{_LIST_SEC})",
    re.IGNORECASE,
)
_NUMBER = re.compile(_NUM, re.IGNORECASE)
_PLAIN = re.compile(r"\d{1,3}")
_OTHER_NAMES = [(name, re.compile(rf"^(?:{p})$", re.IGNORECASE)) for name, p in _OTHER_NAMED]


# --- legal-status notes -----------------------------------------------------------------------

BNS_106_2_NOTE = ("BNS 106(2) (hit-and-run) has not been brought into force (S.O. 850(E), "
                  "23 February 2024); BNS 106(1) is in force.")


def status_note(code: str, section: str) -> str | None:
    """Only real status points: IPC 303 (Mithu), and BNS 106(2) not in force (IPC 304A, BNS 106)."""
    if code == "IPC" and section == "303":
        return mapping_detail.summary_flags("303").get("status_note")
    if code == "IPC" and section == "304A":
        return f"Maps to BNS 106(1), which is in force. {BNS_106_2_NOTE.split(';')[0]}."
    if code == "BNS" and section == "106(2)":
        return "Not in force: " + BNS_106_2_NOTE
    if code == "BNS" and section == "106":
        return "Sub-section (2) of BNS 106 (hit-and-run) is not in force; sub-section (1) is."
    return None


# --- lookup -----------------------------------------------------------------------------------

def _key(number: str) -> str:
    return number.upper().replace("-", "")


def _other_name(code_text: str) -> str:
    text = " ".join(code_text.split())
    for name, pattern in _OTHER_NAMES:
        if pattern.match(text):
            return name
    text = re.sub(r"\s*,?\s*\d{4}$", "", text)  # "Arms Act, 1959" and "Arms Act" are one Act
    return re.sub(r"^the\s+", "", text, flags=re.IGNORECASE)


def _title(code: str, section: str) -> str | None:
    entry = section_texts.get(code, section) or section_texts.get(code, section_texts.base_number(section))
    return entry["title"] if entry else None


def _has_detail(code: str, section: str) -> bool:
    """Whether /mapping/detail/{code}/{section} answers (its own 404 rule)."""
    return bool(mapping_detail.find_row(code, section) or section_texts.collision_for(section)
                or section_texts.get(code, section))


def meaning(code: str, section: str) -> dict[str, Any]:
    """What one IPC or BNS section maps to, with collision, status note and title."""
    row = mapping_detail.find_row(code, section)
    other = "BNS" if code == "IPC" else "IPC"
    mapped, read_as = [], None
    if row:
        target = row["bns_section"] if code == "IPC" else row["ipc_section"]
        mapped.append({"code": other, "section": target, "title": _title(other, target)})
        own = row["ipc_section"] if code == "IPC" else row["bns_section"]
        if own.upper() != section.upper():
            read_as = own
    return {
        "code": code,
        "section": section,
        "title": (row["section_title"] if row else None) or _title(code, section),
        "mapped": mapped,
        "read_as": read_as,
        "in_table": row is not None,
        "collision": section_texts.collision_for(section),
        "status_note": status_note(code, section),
        "has_detail": _has_detail(code, section),
    }


# --- detection --------------------------------------------------------------------------------

def _expand(list_text: str, base: int) -> list[tuple[str, int, int]]:
    """(section, start, end) per section a list names; a range "34 to 40" gives each of 34..40 the
    span of the whole range."""
    numbers = list(_NUMBER.finditer(list_text))
    out: list[tuple[str, int, int]] = []
    i = 0
    while i < len(numbers):
        a = numbers[i]
        b = numbers[i + 1] if i + 1 < len(numbers) else None
        if b and re.fullmatch(_TO, list_text[a.end(): b.start()], re.IGNORECASE):
            lo, hi = a.group(), b.group()
            if _PLAIN.fullmatch(lo) and _PLAIN.fullmatch(hi) and 0 < int(hi) - int(lo) <= MAX_RANGE:
                out.extend((str(n), base + a.start(), base + b.end()) for n in range(int(lo), int(hi) + 1))
                i += 2
                continue
        out.append((_key(a.group()), base + a.start(), base + a.end()))
        i += 1
    return out


def find_references(text: str) -> list[dict[str, Any]]:
    """Every reference in document order: {code: IPC|BNS|unstated|other, act, offset, snippet,
    sections: [(section, start, end)]}. References never overlap."""
    refs = []
    for m in REFERENCE.finditer(text):
        if m.group("list_a") is not None:
            list_key = "list_a"
            if m.group("a_ipc"):
                code, act = "IPC", None
            elif m.group("a_bns"):
                code, act = "BNS", None
            else:
                code, act = "other", _other_name(m.group("a_other"))
        elif m.group("list_b") is not None:
            list_key = "list_b"
            code = "IPC" if re.match(_IPC, m.group("b_code"), re.IGNORECASE) else "BNS"
            act = None
        else:
            list_key, code, act = "list_c", "unstated", None
        refs.append({
            "code": code,
            "act": act,
            "offset": m.start(),
            "snippet": m.group(),
            "sections": _expand(m.group(list_key), m.start(list_key)),
        })
    return refs


def check_text(text: str) -> dict[str, Any]:
    """The checker's result: references (for highlighting) and sections grouped by (code, section)
    in order of first mention."""
    refs = find_references(text)
    groups: dict[tuple, dict[str, Any]] = {}
    for ref_index, ref in enumerate(refs):
        for section, start, end in ref["sections"]:
            key = (ref["code"], ref["act"], section)
            if key not in groups:
                groups[key] = _result(ref["code"], ref["act"], section)
            group = groups[key]
            mention = {"offset": ref["offset"], "snippet": ref["snippet"], "start": start, "end": end,
                       "number": text[start:end], "reference": ref_index}
            if not any(x["start"] == start and x["reference"] == ref_index for x in group["mentions"]):
                group["mentions"].append(mention)
                group["count"] = len(group["mentions"])
    references = [{"index": i, "code": r["code"], "act": r["act"], "offset": r["offset"],
                   "length": len(r["snippet"]), "snippet": r["snippet"]} for i, r in enumerate(refs)]
    sections = list(groups.values())
    for i, s in enumerate(sections):
        s["index"] = i
    for ref in references:
        ref["sections"] = [s["index"] for s in sections if any(x["reference"] == ref["index"] for x in s["mentions"])]
    return {"references": references, "sections": sections, "summary": _summary(sections)}


def _result(code: str, act: str | None, section: str) -> dict[str, Any]:
    base = {"code": code, "act": act, "section": section, "count": 0, "mentions": []}
    if code in ("IPC", "BNS"):
        return {**base, **meaning(code, section)}
    if code == "unstated":
        return {**base, "meanings": [meaning("IPC", section), meaning("BNS", section)]}
    return {**base, "note": "other Act, not mapped"}


def _summary(sections: list[dict[str, Any]]) -> dict[str, int]:
    count = {"IPC": 0, "BNS": 0, "unstated": 0, "other": 0}
    for s in sections:
        count[s["code"]] += 1
    return {**count, "sections": len(sections), "mentions": sum(s["count"] for s in sections),
            "collisions": sum(1 for s in sections if s.get("collision")),
            "status_notes": sum(1 for s in sections if s.get("status_note"))}


# --- routes -----------------------------------------------------------------------------------

router = APIRouter()


class CheckTextRequest(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_CHARS)


@router.post("/mapping/check-text")
def check_text_route(request: CheckTextRequest,
                     user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:  # any role, no Gemini
    return {**check_text(request.text), "char_count": len(request.text), "truncated": False}


@router.post("/mapping/check-file")
async def check_file_route(file: UploadFile = File(...),
                           user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:
    """A .txt or .pdf (no images): the app's own extraction, the first MAX_CHARS characters checked,
    and that text returned so the page can highlight it."""
    import documents  # lazy: documents needs the Gemini settings at import

    filename = file.filename or ""
    suffix = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
    try:
        if suffix not in FILE_SUFFIXES:
            raise HTTPException(status_code=400, detail="Upload a .txt or .pdf file.")
        data = await file.read()
    finally:
        await file.close()
    extracted = documents._extract_pdf_text(data) if suffix == ".pdf" else documents._extract_text_file(data)
    text = extracted[:MAX_CHARS]
    return {**check_text(text), "filename": filename, "text": text,
            "char_count": len(extracted), "truncated": len(extracted) > MAX_CHARS}
