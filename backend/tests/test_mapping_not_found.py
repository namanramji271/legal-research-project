"""/mapping 404s carry a friendly message with the table size. The lookups are monkeypatched, so
mapping.db is never created or refreshed; the CSV is only read."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import mapping  # noqa: E402


def _csv_rows() -> int:
    with mapping.CSV_PATH.open(newline="", encoding="utf-8") as handle:
        return sum(1 for _ in csv.DictReader(handle))


def test_table_size_is_the_csv_rows_served() -> None:
    assert mapping.mapping_table_size() == _csv_rows() == 18


@pytest.mark.parametrize("route, code", [(mapping.get_ipc_for_bns, "BNS"), (mapping.get_bns_for_ipc, "IPC")])
def test_unknown_section_gives_friendly_404(monkeypatch: pytest.MonkeyPatch, route, code: str) -> None:
    monkeypatch.setattr(mapping, "find_by_bns", lambda section: None)
    monkeypatch.setattr(mapping, "find_by_ipc", lambda section: None)
    with pytest.raises(HTTPException) as caught:
        route("302")
    assert caught.value.status_code == 404
    assert caught.value.detail == f"{code} 302 is not in this tool's mapping table (18 sections covered)"


def test_found_section_is_returned_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    row = {"ipc_section": "302", "bns_section": "103(1)", "title": "Murder", "notes": ""}
    monkeypatch.setattr(mapping, "find_by_ipc", lambda section: row)
    assert mapping.get_bns_for_ipc("302") == row
