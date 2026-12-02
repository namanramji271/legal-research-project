"""GET /mapping/all: the rows the landing "Try a section number" box and the IPC <-> BNS overview
read. Same sources as /mapping/detail (mapping.load_mapping_rows, section_texts); no Gemini."""

from __future__ import annotations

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


def _data():
    response = client.get("/mapping/all")  # no Authorization header: public
    assert response.status_code == 200
    return response.json()


def test_rows_are_the_csv_plus_confirmed_extras():
    data = _data()
    pairs = [(r["ipc_section"], r["bns_section"]) for r in data["rows"]]
    assert pairs == [(r["ipc_section"], r["bns_section"]) for r in mapping.load_mapping_rows()]
    assert data["table_size"] == 18 and data["confirmed_extras"] == 2 and len(pairs) == 20
    assert ("302", "103(1)") in pairs and ("304A", "106(1)") in pairs and ("34", "3(5)") in pairs


def test_every_row_opens_in_mapping_detail():
    for row in _data()["rows"]:
        detail = mapping_detail.detail("IPC", row["ipc_section"])
        assert detail["mapping"]["bns_section"] == row["bns_section"]
        assert detail["changed"] == row["changed"]


def test_collisions_match_the_detail_page():
    numbers = {c["number"] for c in _data()["collisions"]}
    assert {"103", "34", "302"} <= numbers
    assert "304A" not in numbers
    for number in ("103", "34"):
        assert mapping_detail.detail("IPC", number)["collision"]["number"] == number


def test_unmapped_sections_exclude_mapped_ones_and_their_parents():
    keys = {(s["code"], s["section"]) for s in _data()["unmapped_sections"]}
    assert ("BNS", "302") in keys and ("IPC", "41") in keys
    for mapped in (("BNS", "103"), ("BNS", "106"), ("BNS", "3"), ("IPC", "302"), ("BNS", "41")):
        assert mapped not in keys


def test_out_of_scope_number_is_absent():
    data = _data()
    numbers = {r["ipc_section"] for r in data["rows"]} | {r["bns_section"] for r in data["rows"]}
    numbers |= {s["section"] for s in data["unmapped_sections"]}
    assert "200" not in numbers
