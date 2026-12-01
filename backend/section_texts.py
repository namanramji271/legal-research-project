"""Official IPC/BNS section texts for the mapping page (backend/reference/section_texts.json, built by
scripts/fetch_section_texts.py), a word-level diff between two texts, and number collisions.

A collision is a section number that exists in both codes with a different meaning, among the
numbers this tool maps (either side of the mapping table or the confirmed extras), e.g. IPC 100
(private defence extending to causing death) vs BNS 100 (culpable homicide). They are computed from
the stored titles, never typed in. No network, no Gemini.
"""

from __future__ import annotations

import difflib
import json
import re
from functools import lru_cache
from pathlib import Path

import mapping

SECTION_TEXTS_FILE = Path(__file__).resolve().parent / "reference" / "section_texts.json"

_TOKEN = re.compile(r"\n|[^\s]+")
_SUB_SECTION = re.compile(r"^(\d+[A-Z]*)\(\d+\)$")
# Typographic variants that are not a change in wording.
_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-"})


@lru_cache(maxsize=1)
def _data() -> dict:
    with SECTION_TEXTS_FILE.open(encoding="utf-8") as handle:
        return json.load(handle)


def clear_cache() -> None:
    _data.cache_clear()
    collisions.cache_clear()


def all_sections() -> list[dict]:
    return list(_data()["sections"])


def sources() -> dict:
    return dict(_data()["sources"])


@lru_cache(maxsize=1)
def _index() -> dict[tuple[str, str], dict]:
    return {(e["code"], e["section"].upper()): e for e in _data()["sections"]}


def get(code: str, section: str) -> dict | None:
    """The stored entry for e.g. ("IPC", "302") or ("BNS", "103(1)"), or None."""
    return _index().get((code.upper(), section.strip().upper()))


def _compare_key(token: str) -> str:
    """Brackets (IPC amendment marks), typographic quotes and case are not wording changes."""
    return token.translate(_QUOTES).strip("[]").casefold()


def word_diff(old: str, new: str) -> list[dict[str, str]]:
    """Word-level diff of two texts: [{"op": "equal" | "removed" | "added", "text": ...}] in reading
    order. Tokens are words with their punctuation, and "\\n" for a paragraph break; "equal" spans
    carry the new text's tokens. Joining one side's spans with spaces gives that side's text."""
    old_tokens, new_tokens = _TOKEN.findall(old or ""), _TOKEN.findall(new or "")
    matcher = difflib.SequenceMatcher(a=[_compare_key(t) for t in old_tokens],
                                      b=[_compare_key(t) for t in new_tokens], autojunk=False)
    ops: list[dict[str, str]] = []

    def push(op: str, tokens: list[str]) -> None:
        if not tokens:
            return
        text = " ".join(tokens).replace(" \n ", "\n").replace("\n ", "\n").replace(" \n", "\n")
        if ops and ops[-1]["op"] == op:
            ops[-1]["text"] += ("" if ops[-1]["text"].endswith("\n") or text.startswith("\n") else " ") + text
        else:
            ops.append({"op": op, "text": text})

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            push("equal", new_tokens[j1:j2])
        else:
            push("removed", old_tokens[i1:i2])
            push("added", new_tokens[j1:j2])
    return ops


def diff_stats(ops: list[dict[str, str]]) -> dict[str, int]:
    counts = {"equal": 0, "removed": 0, "added": 0}
    for op in ops:
        counts[op["op"]] += len([t for t in _TOKEN.findall(op["text"]) if t != "\n"])
    return counts


def base_number(section: str) -> str:
    match = _SUB_SECTION.match(section.upper())
    return match.group(1) if match else section.upper()


def _same_meaning(title_a: str, title_b: str) -> bool:
    def norm(title: str) -> str:
        return re.sub(r"[^a-z0-9 ]", "", title.casefold().translate(_QUOTES)).replace(" the ", " ").strip()
    return norm(title_a) == norm(title_b)


@lru_cache(maxsize=1)
def collisions() -> dict[str, dict]:
    """Number -> {"number", "IPC": {section, title}, "BNS": {section, title}} for every number in this
    tool's mapping (either side, sub-sections by their base number) that both codes use with a
    different title."""
    numbers = set()
    for row in mapping.load_mapping_rows():
        numbers.add(base_number(row["ipc_section"]))
        numbers.add(base_number(row["bns_section"]))
    result = {}
    for number in sorted(numbers, key=_sort_key):
        ipc, bns = get("IPC", number), get("BNS", number)
        if ipc and bns and not _same_meaning(ipc["title"], bns["title"]):
            result[number] = {"number": number,
                              "IPC": {"section": number, "title": ipc["title"]},
                              "BNS": {"section": number, "title": bns["title"]}}
    return result


def collision_for(section: str) -> dict | None:
    return collisions().get(base_number(section))


def _sort_key(number: str) -> tuple:
    match = re.match(r"^(\d+)([A-Z]*)$", number)
    return (int(match.group(1)), match.group(2)) if match else (10**6, number)


def public_entry(entry: dict | None) -> dict | None:
    """The fields the page shows for one section."""
    if entry is None:
        return None
    keys = ("code", "section", "title", "text", "illustrations", "source_url", "source_note",
            "retrieved_on", "extract_of", "pdf_pages", "amendment_footnotes", "uncertain")
    return {k: entry[k] for k in keys if k in entry}
