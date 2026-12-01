import csv
import re
import sqlite3
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, HTTPException

router = APIRouter()

DATA_DIR = Path(__file__).resolve().parent / "data"
CSV_PATH = DATA_DIR / "ipc_bns_mapping.csv"
DB_PATH = DATA_DIR / "mapping.db"

# Confirmed IPC -> BNS mappings deliberately kept out of the CSV (its SHA-256 is frozen in
# backend/eval/gold_v2/gold_spec_v2.md section 3, which records these with their sources).
CONFIRMED_EXTRA_IPC_BNS = {"34": "3(5)", "149": "190"}
CONFIRMED_EXTRA_ROWS = (
    {"ipc_section": "34", "bns_section": "3(5)",
     "section_title": "Acts done by several persons in furtherance of common intention",
     "notes": "Confirmed mapping kept out of the CSV; source: UP Police BNS-IPC comparative table "
              "and CAPT Bhopal BNS-IPC correspondence table (gold_spec_v2.md section 3)"},
    {"ipc_section": "149", "bns_section": "190",
     "section_title": "Every member of unlawful assembly guilty of offence committed in prosecution of common object",
     "notes": "Confirmed mapping kept out of the CSV; source: CAPT Bhopal BNS-IPC correspondence table "
              "(gold_spec_v2.md section 3)"},
)


def load_mapping_rows() -> list[dict[str, str]]:
    """The CSV rows plus the confirmed extras, read-only (no mapping.db is written)."""
    with CSV_PATH.open(newline="", encoding="utf-8") as csv_file:
        rows = [{k: (v or "").strip() for k, v in row.items()} for row in csv.DictReader(csv_file)]
    return rows + [dict(row) for row in CONFIRMED_EXTRA_ROWS]


def initialize_database() -> None:
    """Create or refresh the SQLite mapping database from the canonical CSV."""
    needs_refresh = (
        not DB_PATH.exists()
        or DB_PATH.stat().st_mtime < CSV_PATH.stat().st_mtime
    )
    if not needs_refresh:
        return

    with sqlite3.connect(DB_PATH) as connection:
        connection.execute("DROP TABLE IF EXISTS ipc_bns_mapping")
        connection.execute(
            """
            CREATE TABLE ipc_bns_mapping (
                ipc_section TEXT NOT NULL,
                bns_section TEXT NOT NULL,
                section_title TEXT NOT NULL,
                notes TEXT NOT NULL
            )
            """
        )
        with CSV_PATH.open(newline="", encoding="utf-8") as csv_file:
            rows = csv.DictReader(csv_file)
            connection.executemany(
                """
                INSERT INTO ipc_bns_mapping
                    (ipc_section, bns_section, section_title, notes)
                VALUES
                    (:ipc_section, :bns_section, :section_title, :notes)
                """,
                rows,
            )


def _find_by(column: str, section: str):
    initialize_database()
    with sqlite3.connect(DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            f"""
            SELECT ipc_section, bns_section, section_title AS title, notes
            FROM ipc_bns_mapping
            WHERE {column} = ?
            """,
            (section,),
        ).fetchone()
    return dict(row) if row else None


def find_by_ipc(section: str):
    return _find_by("ipc_section", section)


def find_by_bns(section: str):
    return _find_by("bns_section", section)


def mapping_table_size() -> int:
    """Rows the /mapping endpoints serve: the CSV only (the confirmed extras are not served)."""
    return len(load_mapping_rows()) - len(CONFIRMED_EXTRA_ROWS)


def not_in_table_message(code: str, section: str) -> str:
    """The 404 text the mapping page shows as a neutral note, e.g. "BNS 302 is not in this
    tool's mapping table (18 sections covered)"."""
    return f"{code} {section} is not in this tool's mapping table ({mapping_table_size()} sections covered)"


@router.get("/mapping/ipc/{section}")
def get_bns_for_ipc(section: str):
    result = find_by_ipc(section)
    if not result:
        raise HTTPException(status_code=404, detail=not_in_table_message("IPC", section))
    return result


@router.get("/mapping/bns/{section}")
def get_ipc_for_bns(section: str):
    result = find_by_bns(section)
    if not result:
        raise HTTPException(status_code=404, detail=not_in_table_message("BNS", section))
    return result


# --- BNS equivalents of the IPC sections a judgment cites ------------------------------------

# A CSV note means "no real change" when it says the wording was retained or the substance is
# unchanged (IPC 300: clauses relabelled). Any other note describes a real change (textual
# change, new provision, expanded scope, replaced wording).
_UNCHANGED_NOTE_MARKERS = ("wording retained", "substance unchanged")
# Explicit overrides of the note rule, by IPC section. IPC 302 -> BNS 103(1): 103(1) carries the
# same punishment as 302 (death or imprisonment for life, and fine); the CSV note is about the
# separate new provision 103(2) (mob lynching), so 302 is not a change. Its note is kept as info.
_CHANGED_OVERRIDES = {"302": False}
_SECTION_PREFIX = re.compile(r"^(?:IPC|I\.P\.C\.?|SECTIONS?|SECS?\.?|SS?\.)\s*", re.IGNORECASE)
_SECTION_SUFFIX = re.compile(r"\s*(?:OF\s+(?:THE\s+)?)?(?:IPC|I\.P\.C\.?|INDIAN PENAL CODE)$", re.IGNORECASE)
_SECTION = re.compile(r"^(\d{1,3}[A-Z]{0,2})\b")
_RANGE = re.compile(r"^(\d{1,3})\s*(?:-|–|to)\s*(\d{1,3})$", re.IGNORECASE)
_MAX_RANGE = 50  # a longer "range" is treated as unparseable rather than expanded


def note_is_change(note: str | None) -> bool:
    """True when a mapping note describes a real change in the law."""
    text = (note or "").strip().lower()
    return bool(text) and not any(marker in text for marker in _UNCHANGED_NOTE_MARKERS)


@lru_cache(maxsize=1)
def _equivalents_by_ipc() -> dict[str, dict]:
    extras = {row["ipc_section"] for row in CONFIRMED_EXTRA_ROWS}
    table = {}
    for row in load_mapping_rows():
        ipc = row["ipc_section"].upper()
        if ipc in table:
            continue
        is_extra = ipc in extras  # provenance notes, no change information
        table[ipc] = {
            "ipc": row["ipc_section"],
            "bns": row["bns_section"],
            "title": row["section_title"] or None,
            "changed": False if is_extra else _CHANGED_OVERRIDES.get(ipc, note_is_change(row["notes"])),
            "note": None if is_extra else (row["notes"] or None),
        }
    return table


def _section_keys(value: object) -> list[str]:
    """'302', ' IPC 302 ', 's. 304 Part II' -> one key; '96-106' / '96 to 106' -> each section.
    Unparseable values come back unchanged (stripped) so they are reported as unmapped."""
    raw = str(value).strip()
    text = _SECTION_SUFFIX.sub("", _SECTION_PREFIX.sub("", raw)).strip().upper()
    span = _RANGE.match(text)
    if span:
        low, high = int(span.group(1)), int(span.group(2))
        if low <= high and high - low <= _MAX_RANGE:
            return [str(n) for n in range(low, high + 1)]
        return [raw]
    match = _SECTION.match(text)
    return [match.group(1)] if match else [raw]


def bns_equivalents(ipc_sections: object) -> list[dict]:
    """For each IPC section (in order, once): {ipc, bns, title, changed, note} from the CSV plus
    the confirmed extras. Unmapped sections get bns/title/note None and changed False."""
    if isinstance(ipc_sections, str):
        ipc_sections = [part for part in re.split(r"[,;/]", ipc_sections) if part.strip()]
    table = _equivalents_by_ipc()
    result, seen = [], set()
    for value in ipc_sections or []:
        for key in _section_keys(value):
            if not key or key in seen:
                continue
            seen.add(key)
            mapped = table.get(key)
            result.append(dict(mapped) if mapped else
                          {"ipc": key, "bns": None, "title": None, "changed": False, "note": None})
    return result
