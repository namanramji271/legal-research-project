"""BNS -> IPC query translation for retrieval.

Corpus v2 predates the Bharatiya Nyaya Sanhita (BNS), so judgments cite IPC numbers only, and BNS
numbers collide with unrelated IPC sections (BNS 100-106 are homicide, IPC 100-106 private defence;
BNS 34-44 are private defence, IPC 34-44 other provisions; the full list, computed from the official
titles, is section_texts.collisions()). translate_query() finds EXPLICIT BNS
references and REPLACES each with its IPC form, so the colliding number does not stay in the query:

    "Section 103(1) BNS"                       -> "Section 302 IPC"
    "BNS 103(1)" / "BNS section 41"            -> "IPC 302" / "IPC section 103"
    "s. 101 of the Bharatiya Nyaya Sanhita"    -> "s. 300 of the IPC"
    "Sections 34 to 40 BNS"                    -> "Sections 96 to 102 IPC"
    "Section 103(1) read with Section 3(5) BNS" -> "Section 302 read with Section 34 IPC"

Lookup: an exact BNS key in ipc_bns_mapping.csv or the confirmed extras (mapping.py); a plain number N
maps through the row N(1) (103 -> 302). Anything else (e.g. 103(2), the new mob-lynching provision) is
unmapped: it stays in the query as "Section ... BNS" and is reported with ipc None. Bare numbers with no
code ("Section 103"), IPC references and BSA references are left unchanged.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

import config
import mapping

UNMAPPED_NOTE = "no IPC mapping in this tool"
MAX_RANGE = 20

_CODE = r"(?<![A-Za-z])(?:B\.?\s?N\.?\s?S\.?(?![A-Za-z])|Bharatiya\s+Nyaya\s+Sanhita(?:\s*,?\s*2023)?)"
_SEC = r"(?<![A-Za-z])(?:Sections?|Secs?\.|ss?\.)"
_NUM = r"\d{1,3}(?:\(\d{1,2}\))?(?![\d(])"
_SEP = r"(?:\s*,\s*(?:(?:and|or)\s+)?|\s+(?:and|or|read\s+with)\s+|\s*[&/]\s*)"
_TO = r"\s+to\s+"
# A list that starts with a section word may name the word again after any separator except "to"
# ("Sections 34 to 40", "Section 103(1) read with Section 3(5)"). A bare list has no section words, so
# "Exception 2 to Section 101 BNS" is never read as a range starting at 2.
_LIST_SEC = rf"{_SEC}\s*{_NUM}(?:{_SEP}(?:{_SEC}\s*)?{_NUM}|{_TO}{_NUM})*"
_LIST_BARE = rf"(?<![\w(.]){_NUM}(?:(?:{_SEP}|{_TO}){_NUM})*"
BNS_REFERENCE = re.compile(
    rf"(?P<list_a>{_LIST_SEC}|{_LIST_BARE})\s*,?\s*(?:of\s+(?:the\s+)?)?(?P<code_a>{_CODE})"
    rf"|(?P<code_b>{_CODE})\s*(?P<list_b>(?:{_SEC}\s*)?{_NUM}(?:{_SEP}(?:{_SEC}\s*)?{_NUM}|{_TO}{_NUM})*)",
    re.IGNORECASE,
)
_NUMBER = re.compile(_NUM)
_PLAIN = re.compile(r"\d{1,3}")


@lru_cache(maxsize=1)
def _by_bns() -> dict[str, dict[str, str]]:
    return {row["bns_section"]: row for row in mapping.load_mapping_rows()}


def lookup_bns(section: str) -> dict[str, str] | None:
    """The mapping row for a BNS section: exact key, or N(1) for a plain number N; else None."""
    rows = _by_bns()
    if section in rows:
        return rows[section]
    if _PLAIN.fullmatch(section) and f"{section}(1)" in rows:
        return rows[f"{section}(1)"]
    return None


def _expand(list_text: str) -> list[dict[str, Any]]:
    """The groups a list names: a single section (one number span) or a range 'A to B' (expanded to
    A..B; the spans of its two endpoints)."""
    numbers = list(_NUMBER.finditer(list_text))
    groups: list[dict[str, Any]] = []
    i = 0
    while i < len(numbers):
        a = numbers[i]
        b = numbers[i + 1] if i + 1 < len(numbers) else None
        if b and re.fullmatch(_TO, list_text[a.end(): b.start()], re.IGNORECASE):
            lo, hi = a.group(), b.group()
            if _PLAIN.fullmatch(lo) and _PLAIN.fullmatch(hi) and 0 < int(hi) - int(lo) <= MAX_RANGE:
                groups.append({"sections": [str(n) for n in range(int(lo), int(hi) + 1)],
                               "spans": [a.span(), b.span()]})
                i += 2
                continue
        groups.append({"sections": [a.group()], "spans": [a.span()]})
        i += 1
    return groups


def _consecutive(ipc_numbers: list[str]) -> bool:
    return all(_PLAIN.fullmatch(x) for x in ipc_numbers) and all(
        int(y) - int(x) == 1 for x, y in zip(ipc_numbers, ipc_numbers[1:]))


def _sections(numbers: list[str], code: str) -> str:
    joined = numbers[0] if len(numbers) == 1 else ", ".join(numbers[:-1]) + " and " + numbers[-1]
    return f"Section{'s' if len(numbers) > 1 else ''} {joined} {code}"


def _entry(bns: str, row: dict[str, str] | None) -> dict[str, Any]:
    if row is None:
        return {"bns": bns, "ipc": None, "title": None, "note": UNMAPPED_NOTE}
    note = row["notes"]
    if row["bns_section"] != bns:
        note = f"BNS {bns} read as BNS {row['bns_section']}. {note}"
    return {"bns": row["bns_section"], "ipc": row["ipc_section"], "title": row["section_title"], "note": note}


def _rewrite(match: re.Match, translations: list[dict[str, Any]]) -> str:
    list_key, code_key = ("list_a", "code_a") if match.group("list_a") is not None else ("list_b", "code_b")
    list_text = match.group(list_key)
    groups = _expand(list_text)
    for g in groups:
        g["rows"] = [lookup_bns(bns) for bns in g["sections"]]
        for bns, row in zip(g["sections"], g["rows"]):
            entry = _entry(bns, row)
            if entry not in translations:
                translations.append(entry)

    in_place = all(row is not None for g in groups for row in g["rows"]) and all(
        _consecutive([row["ipc_section"] for row in g["rows"]]) for g in groups if len(g["sections"]) > 1)
    if in_place:
        # Swap each number (a range's two endpoints) for its IPC number and the code for "IPC".
        edits = []
        offset = match.start()
        list_start = match.start(list_key) - offset
        for g in groups:
            ends = [g["rows"][0], g["rows"][-1]] if len(g["sections"]) > 1 else [g["rows"][0]]
            for (s, e), row in zip(g["spans"], ends):
                edits.append((list_start + s, list_start + e, row["ipc_section"]))
        edits.append((match.start(code_key) - offset, match.end(code_key) - offset, "IPC"))
        text = match.group()
        for s, e, value in sorted(edits, key=lambda x: -x[0]):
            text = text[:s] + value + text[e:]
        return text
    # Some section is unmapped (or a range does not map to consecutive IPC sections): rewrite canonically,
    # keeping unmapped sections labelled BNS so a colliding number is never relabelled as IPC.
    pairs = [(bns, row) for g in groups for bns, row in zip(g["sections"], g["rows"])]
    mapped = list(dict.fromkeys(row["ipc_section"] for _b, row in pairs if row is not None))
    unmapped = list(dict.fromkeys(b for b, row in pairs if row is None))
    parts = ([_sections(mapped, "IPC")] if mapped else []) + ([_sections(unmapped, "BNS")] if unmapped else [])
    return " and ".join(parts)


def translate_query(text: str, enabled: bool | None = None) -> tuple[str, list[dict[str, Any]]]:
    """(retrieval_query, translations). With translation off (QUERY_TRANSLATION=off, or
    enabled=False) the text is returned unchanged with no translations."""
    if enabled is None:
        enabled = config.SETTINGS.query_translation
    if not enabled or not text:
        return text, []
    translations: list[dict[str, Any]] = []
    query = BNS_REFERENCE.sub(lambda m: _rewrite(m, translations), text)
    return query, translations


def prompt_note(translations: list[dict[str, Any]]) -> str:
    """One prompt line telling the model how the BNS sections in the question map to IPC."""
    mapped = [t for t in translations if t["ipc"]]
    if not mapped:
        return ""
    pairs = "; ".join(f"BNS {t['bns']} corresponds to IPC {t['ipc']}" for t in mapped)
    return f"Note: the judgments use IPC numbering; {pairs}."
