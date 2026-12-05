"""GET /mapping/detail/{code}/{section}: everything the mapping page shows for one lookup.

- mapping: the IPC <-> BNS row (CSV + confirmed extras; a plain BNS number N also matches N(1)).
- texts: the official IPC and BNS texts (section_texts.py) and a word-level diff of the main text.
- summary: the one-line plain-English summary (reference/mapping_summaries.json) with its basis, and
  where set its key_difference (one line for the translation notice), legal status (status,
  status_note) and case_notes (shown beside a listed case, e.g. Mithu on IPC 303).
- changed: the same changed/unchanged rule as the BNS badges (mapping._equivalents_by_ipc).
- collision: when the looked-up number means something else in the other code.
- cases: the corpus v2 judgments whose ipc_sections metadata lists the IPC section.

The existing /mapping/ipc and /mapping/bns endpoints are unchanged. No Gemini.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException

import config
from decision_year import decision_year
import mapping
import section_texts

router = APIRouter()

SUMMARIES_FILE = Path(__file__).resolve().parent / "reference" / "mapping_summaries.json"
TOP_CASES = 5
CASE_ORDER_RULE = ("Judgments that cite the fewest IPC sections come first (the section is more likely "
                   "their main subject), then the most recent.")
_PLAIN = re.compile(r"^\d{1,3}$")


@lru_cache(maxsize=1)
def _summaries() -> dict[str, dict]:
    with SUMMARIES_FILE.open(encoding="utf-8") as handle:
        return {k.upper(): v for k, v in json.load(handle)["summaries"].items()}


def find_row(code: str, section: str) -> dict[str, str] | None:
    """The mapping row (CSV + confirmed extras) for an IPC or BNS section; BNS N also matches N(1)."""
    key = section.strip().upper()
    column = "ipc_section" if code == "IPC" else "bns_section"
    rows = mapping.load_mapping_rows()
    for row in rows:
        if row[column].upper() == key:
            return row
    if code == "BNS" and _PLAIN.match(key):
        for row in rows:
            if row[column].upper() == f"{key}(1)":
                return row
    return None


def not_in_table_message(code: str, section: str) -> str:
    return (f"{code} {section} is not in this tool's mapping table "
            f"({len(mapping.load_mapping_rows())} sections covered)")


# --- (b) cases in this collection ------------------------------------------------------------

@lru_cache(maxsize=1)
def _corpus_records() -> tuple[dict[str, Any], ...] | None:
    """The v2 judgments' metadata (no text), or None when the corpus is not on this server."""
    path = config.corpus_paths("v2").judgments
    if not path.exists():
        return None
    records = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                record = json.loads(line)
                records.append({k: record.get(k) for k in
                                ("doc_id", "case_name", "title", "year", "decision_date", "ipc_sections")})
    return tuple(records)


def _decision_key(record: dict[str, Any]) -> tuple[int, int, int]:
    """(year, month, day) from decision_date "DD-MM-YYYY", falling back to the year."""
    match = re.match(r"^(\d{1,2})-(\d{1,2})-(\d{4})$", str(record.get("decision_date") or ""))
    if match:
        return int(match.group(3)), int(match.group(2)), int(match.group(1))
    return int(record.get("year") or 0), 0, 0


def cases_for_ipc(section: str, records=None) -> dict[str, Any] | None:
    """How many judgments list IPC `section` in ipc_sections, their year range and the top cases
    (fewest IPC sections first, then most recent, then case name). None when there is no corpus."""
    records = _corpus_records() if records is None else records
    if records is None:
        return None
    key = section.strip().upper()
    hits = [r for r in records if key in {str(s).strip().upper() for s in (r.get("ipc_sections") or [])}]
    hits.sort(key=lambda r: (len(r.get("ipc_sections") or []),
                             tuple(-n for n in _decision_key(r)), r.get("case_name") or ""))
    years = [y for y in (decision_year(r) for r in hits) if y]
    return {
        "ipc_section": key,
        "count": len(hits),
        "corpus_size": len(records),
        "year_range": [min(years), max(years)] if years else None,
        # Judgments per decision year (years with none are left out), for the mapping page's chart.
        "by_year": [{"year": y, "count": years.count(y)} for y in sorted(set(years))],
        "order_rule": CASE_ORDER_RULE,
        "top": [{
            "case_name": r["case_name"],
            "title": r.get("title") or r["case_name"],
            "year": decision_year(r),
            "decision_date": r.get("decision_date"),
            "ipc_sections": list(r.get("ipc_sections") or []),
            "search_query": f"{r.get('title') or r['case_name']} section {key} IPC",
            "doc_id": r.get("doc_id"),  # additive (feat/judgment-reader): open the judgment reader
        } for r in hits[:TOP_CASES]],
    }


# --- the endpoint ---------------------------------------------------------------------------

def _summary(ipc: str) -> dict | None:
    entry = _summaries().get(ipc.upper())
    return dict(entry) if entry else None


def _with_case_notes(cases: dict[str, Any] | None, ipc: str) -> dict[str, Any] | None:
    """Add the summary's case note (e.g. "Struck down s.303") to the listed cases it names."""
    notes = (_summaries().get(ipc.upper()) or {}).get("case_notes") or {}
    if cases is None:
        return None
    for case in cases["top"]:
        case["note"] = notes.get(case["case_name"])
    return cases


def summary_flags(ipc: str) -> dict[str, Any]:
    """The display fields /mapping/all carries per row: key_difference, status, status_note."""
    entry = _summaries().get(ipc.upper()) or {}
    return {k: entry.get(k) for k in ("key_difference", "status", "status_note")}


def detail(code: str, section: str) -> dict[str, Any]:
    code = code.strip().upper()
    if code not in ("IPC", "BNS"):
        raise HTTPException(status_code=400, detail="code must be IPC or BNS")
    section = section.strip().upper()
    row = find_row(code, section)
    collision = section_texts.collision_for(section)
    looked_up = section_texts.get(code, section)
    if row is None and collision is None and looked_up is None:
        raise HTTPException(status_code=404, detail=not_in_table_message(code, section))

    result: dict[str, Any] = {
        "query": {"code": code, "section": section},
        "mapping": None,
        "not_in_table": None if row else not_in_table_message(code, section),
        "collision": collision,
        "looked_up_text": None,
        "ipc_text": None, "bns_text": None, "diff": None, "diff_stats": None,
        "summary": None, "changed": None, "cases": None,
        "sources": section_texts.sources(),
    }
    if row is None:
        result["looked_up_text"] = section_texts.public_entry(looked_up)
        return result

    ipc, bns = row["ipc_section"], row["bns_section"]
    equivalent = mapping._equivalents_by_ipc().get(ipc.upper(), {})
    ipc_entry, bns_entry = section_texts.get("IPC", ipc), section_texts.get("BNS", bns)
    result.update({
        "mapping": {"ipc_section": ipc, "bns_section": bns, "title": row["section_title"],
                    "notes": row["notes"] or None,
                    "confirmed_extra": any(r["ipc_section"] == ipc for r in mapping.CONFIRMED_EXTRA_ROWS)},
        "ipc_text": section_texts.public_entry(ipc_entry),
        "bns_text": section_texts.public_entry(bns_entry),
        "summary": _summary(ipc),
        "changed": equivalent.get("changed"),
        "cases": _with_case_notes(cases_for_ipc(ipc), ipc),
    })
    if ipc_entry and bns_entry:
        ops = section_texts.word_diff(ipc_entry["text"], bns_entry["text"])
        result["diff"], result["diff_stats"] = ops, section_texts.diff_stats(ops)
    return result


@router.get("/mapping/detail/{code}/{section}")
def get_mapping_detail(code: str, section: str) -> dict[str, Any]:
    return detail(code, section)


# --- GET /mapping/all: every mapped pair, for the landing box and the number-line overview ----

def all_mappings() -> dict[str, Any]:
    """The rows /mapping/detail can open (CSV + confirmed extras) with both official titles and the
    BNS badge's changed tag, every collision, and the stored sections no row maps (the same number in
    the other code), so a client can say what a number means in each code without its own table."""
    equivalents = mapping._equivalents_by_ipc()
    extras = {row["ipc_section"] for row in mapping.CONFIRMED_EXTRA_ROWS}
    rows, mapped = [], set()
    for row in mapping.load_mapping_rows():
        ipc, bns = row["ipc_section"], row["bns_section"]
        ipc_entry, bns_entry = section_texts.get("IPC", ipc), section_texts.get("BNS", bns)
        # A mapped sub-section (BNS 103(1)) also accounts for its parent entry (BNS 103).
        mapped.update({("IPC", ipc.upper()), ("BNS", bns.upper()),
                       ("BNS", section_texts.base_number(bns))})
        rows.append({
            "ipc_section": ipc,
            "bns_section": bns,
            "title": row["section_title"],
            "ipc_title": ipc_entry["title"] if ipc_entry else None,
            "bns_title": bns_entry["title"] if bns_entry else None,
            "changed": equivalents.get(ipc.upper(), {}).get("changed"),
            "confirmed_extra": ipc in extras,
            **summary_flags(ipc),
        })
    unmapped = [{"code": e["code"], "section": e["section"], "title": e["title"]}
                for e in section_texts.all_sections()
                if (e["code"], e["section"].upper()) not in mapped and not e.get("extract_of")]
    return {
        "rows": rows,
        "table_size": mapping.mapping_table_size(),
        "confirmed_extras": len(mapping.CONFIRMED_EXTRA_ROWS),
        "collisions": list(section_texts.collisions().values()),
        "unmapped_sections": unmapped,
    }


@router.get("/mapping/all")
def get_all_mappings() -> dict[str, Any]:
    return all_mappings()
