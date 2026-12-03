"""Legal status and key differences in reference/mapping_summaries.json (fix/legal-trust, audit L1-L3).

Display data only: /mapping/detail and /mapping/all carry them; nothing here reaches the Gemini
prompt or the citation checker. No Gemini, no corpus needed (case notes are tested on fixtures).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import mapping  # noqa: E402
import mapping_detail  # noqa: E402

app = FastAPI()
app.include_router(mapping_detail.router)
client = TestClient(app)

MITHU = "MITHU, ETC., ETC. versus STATE OF PUNJAB ETC. ETC. [1983] 2 S.C.R. 690"


def _summaries():
    raw = json.loads(mapping_detail.SUMMARIES_FILE.read_text(encoding="utf-8"))
    return raw, raw["summaries"]


def test_every_changed_pair_has_a_key_difference_and_no_other_does():
    _, summaries = _summaries()
    changed = {ipc for ipc, eq in mapping._equivalents_by_ipc().items() if eq.get("changed")}
    with_difference = {ipc.upper() for ipc, entry in summaries.items() if entry.get("key_difference")}
    assert changed == with_difference == {"103", "105", "303", "304", "304A"}


def test_ipc_303_is_marked_struck_down_with_mithu():
    _, summaries = _summaries()
    entry = summaries["303"]
    assert entry["status"] == "struck_down"
    assert "Mithu v. State of Punjab (1983)" in entry["status_note"]
    assert "section 302" in entry["status_note"] and "BNS 104" in entry["status_note"]
    assert entry["case_notes"] == {MITHU: "Struck down s.303"}


def test_bns_106_2_is_marked_not_in_force_with_its_notification():
    raw, summaries = _summaries()
    entry = summaries["304A"]
    assert entry["status"] == "partly_not_in_force"
    assert "106(2)" in entry["status_note"] and "S.O. 850(E)" in entry["status_note"]
    assert "not been brought into force" in entry["summary"]
    assert "S.O. 850(E)" in raw["status_sources"]["304A"] and raw["status_sources"]["checked_on"]


def test_detail_passes_status_through_and_notes_the_named_case(monkeypatch):
    records = (
        {"case_name": MITHU, "title": "MITHU versus STATE OF PUNJAB", "year": 1983,
         "decision_date": "07-04-1983", "ipc_sections": ["302", "303"]},
        {"case_name": "A versus B [1990] 1 S.C.R. 1", "title": "A versus B", "year": 1990,
         "decision_date": "01-01-1990", "ipc_sections": ["302", "303"]},
    )
    monkeypatch.setattr(mapping_detail, "_corpus_records", lambda: records)
    detail = client.get("/mapping/detail/IPC/303").json()
    assert detail["summary"]["status"] == "struck_down"
    notes = {case["case_name"]: case["note"] for case in detail["cases"]["top"]}
    assert notes == {MITHU: "Struck down s.303", "A versus B [1990] 1 S.C.R. 1": None}


def test_mapping_all_rows_carry_the_display_flags():
    rows = {row["ipc_section"]: row for row in client.get("/mapping/all").json()["rows"]}
    assert rows["303"]["status"] == "struck_down"
    assert rows["304A"]["status"] == "partly_not_in_force" and "106(2)" in rows["304A"]["status_note"]
    assert "explosive substance" in rows["103"]["key_difference"]
    assert rows["302"]["key_difference"] is None and rows["302"]["status"] is None
    assert set(rows["299"]) >= {"key_difference", "status", "status_note"}
