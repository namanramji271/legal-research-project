"""The year a judgment was decided, for display.

Corpus v2's ``year`` is the year of the law-report volume the judgment is printed in (the source
dataset's per-year metadata, corpus/sc_source.py). For 27 of the 481 judgments, decided late in a
year and reported in the next year's volume, that is one year after the decision. Every v2
record also carries ``decision_date`` ("DD-MM-YYYY"), so responses show the decision year.

Only what responses show changes. The ``year`` stored in the corpus files and the chunk metadata,
and the one in the Gemini prompt (qa.build_prompt), are unchanged, so answer-cache keys stay the
same. The report-volume year inside a citation ("[2008] 7 S.C.R. 905") is part of the case name
and is printed as written.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any

import config

_DATE = re.compile(r"^\s*(\d{1,2})-(\d{1,2})-(\d{4})\s*$")


def decision_year(record: dict[str, Any]) -> int | None:
    """The year of ``decision_date`` ("DD-MM-YYYY"), else ``year``, else None."""
    match = _DATE.match(str(record.get("decision_date") or ""))
    if match:
        return int(match.group(3))
    year = record.get("year")
    try:
        return int(year) if year not in (None, "") else None
    except (TypeError, ValueError):
        return None


@lru_cache(maxsize=4)
def _years_by_case(path_text: str) -> dict[str, int]:
    from pathlib import Path

    path = Path(path_text)
    years: dict[str, int] = {}
    if not path.exists():
        return years
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                record = json.loads(line)
                year = decision_year(record)
                if record.get("case_name") and year is not None:
                    years[record["case_name"]] = year
    return years


def years_by_case() -> dict[str, int]:
    """case_name -> decision year for the active corpus ({} when its judgments file is missing)."""
    return _years_by_case(str(config.corpus_paths().judgments))


def with_decision_year(results: list[dict[str, Any]], years: dict[str, int] | None = None) -> list[dict[str, Any]]:
    """Set each result's ``year`` to its judgment's decision year, in place; unknown cases keep theirs.

    Use on response records only (chunk records feed the Gemini prompt, which must not change)."""
    years = years_by_case() if years is None else years
    for result in results:
        year = years.get(result.get("case_name") or "")
        if year is not None:
            result["year"] = year
    return results
