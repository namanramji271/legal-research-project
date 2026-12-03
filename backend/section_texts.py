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
_EDGE_PUNCT = re.compile(r"^\W+|\W+$")
_CLAUSE_LABEL = re.compile(r"^\((\d+|[a-z])\)$")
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
    """What a word is compared by: punctuation and brackets around it (IPC amendment marks, a comma
    or full stop after it), typographic quotes and case are not wording changes. Punctuation inside
    a word stays ("3(5)", "house-breaking")."""
    return _EDGE_PUNCT.sub("", token.translate(_QUOTES)).casefold()


def _words(text: str) -> list[str]:
    """Tokens: words with the punctuation attached to them, and "\n" for a paragraph break. A token
    that is only punctuation (a dash, a stray ".") joins the word before it, so it is never a change
    of its own."""
    tokens: list[str] = []
    for token in _TOKEN.findall(text or ""):
        if token != "\n" and not _compare_key(token) and tokens and tokens[-1] != "\n":
            tokens[-1] += " " + token
        else:
            tokens.append(token)
    return tokens


def _split_label(tokens: list[str]) -> tuple[str | None, list[str]]:
    """A clause label at the very start of an extract ("(1)" of BNS 103(1)) is a label, not wording."""
    if tokens and _CLAUSE_LABEL.match(tokens[0]):
        return tokens[0], tokens[1:]
    return None, tokens


def _glue(left: str, right: str) -> str:
    if not left:
        return right
    return left + ("" if left.endswith("\n") or right.startswith("\n") else " ") + right


def _join(tokens: list[str]) -> str:
    out = ""
    for token in tokens:
        out = _glue(out, token)
    return out


def word_diff(old: str, new: str) -> list[dict[str, str]]:
    """Word-level diff of two texts, in reading order:
      {"op": "equal", "text": <new side's words>, "old_text": <old side's words>}
      {"op": "removed" | "added", "text": ...}
      {"op": "label", "side": "old" | "new", "text": "(1)"}: a leading clause label on one side only
    Words are compared without the punctuation around them (_compare_key), so punctuation alone is
    never a change; each side keeps its own text for display (side_text rebuilds either side)."""
    old_label, old_tokens = _split_label(_words(old))
    new_label, new_tokens = _split_label(_words(new))
    matcher = difflib.SequenceMatcher(a=[_compare_key(t) for t in old_tokens],
                                      b=[_compare_key(t) for t in new_tokens], autojunk=False)
    ops: list[dict[str, str]] = []

    def push(op: str, tokens: list[str], old_side: list[str] | None = None) -> None:
        if not tokens:
            return
        if ops and ops[-1]["op"] == op:
            ops[-1]["text"] = _glue(ops[-1]["text"], _join(tokens))
            if old_side is not None:
                ops[-1]["old_text"] = _glue(ops[-1]["old_text"], _join(old_side))
            return
        entry = {"op": op, "text": _join(tokens)}
        if old_side is not None:
            entry["old_text"] = _join(old_side)
        ops.append(entry)

    if old_label and new_label and _compare_key(old_label) == _compare_key(new_label):
        push("equal", [new_label], [old_label])
    else:
        for side, label in (("old", old_label), ("new", new_label)):
            if label:
                ops.append({"op": "label", "side": side, "text": label})
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            push("equal", new_tokens[j1:j2], old_tokens[i1:i2])
        else:
            push("removed", old_tokens[i1:i2])
            push("added", new_tokens[j1:j2])
    return ops


def side_text(ops: list[dict[str, str]], side: str) -> str:
    """One side's text ("old" or "new") rebuilt from word_diff's spans."""
    out = ""
    for op in ops:
        if op["op"] == "label":
            text = op["text"] if op["side"] == side else ""
        elif op["op"] == "equal":
            text = op["old_text"] if side == "old" else op["text"]
        else:
            text = op["text"] if op["op"] == ("removed" if side == "old" else "added") else ""
        if text:
            out = _glue(out, text)
    return out


def diff_stats(ops: list[dict[str, str]]) -> dict[str, int]:
    """Words per op; labels and punctuation are not counted."""
    counts = {"equal": 0, "removed": 0, "added": 0}
    for op in ops:
        if op["op"] in counts:
            counts[op["op"]] += len([t for t in _TOKEN.findall(op["text"]) if t != "\n" and _compare_key(t)])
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
