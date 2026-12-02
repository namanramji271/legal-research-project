"""GET /evidence/qa-check (D7): the committed QA check v2 summary, as is, read-only, no auth."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import evidence  # noqa: E402


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(evidence.router)
    return TestClient(app)


def test_returns_the_committed_summary_unchanged() -> None:
    response = _client().get("/evidence/qa-check")
    assert response.status_code == 200
    on_disk = json.loads(evidence.QA_CHECK_SUMMARY.read_text(encoding="utf-8"))
    assert response.json() == on_disk


def test_the_numbers_the_popover_shows() -> None:
    summary = _client().get("/evidence/qa-check").json()
    totals = summary["summary"]
    assert (totals["completed"], totals["passed"], totals["passed_strict"]) == (20, 20, 18)
    assert totals["unverified_citations_total"] == 0
    assert totals["per_category"]["trap"]["passed_strict"] == 3
    assert len(summary["questions"]) == 20
    # Counts only: no question or answer text is served.
    assert all("question" not in q and "answer" not in q for q in summary["questions"])


def test_is_read_only() -> None:
    client = _client()
    assert client.post("/evidence/qa-check").status_code == 405
    assert client.put("/evidence/qa-check").status_code == 405


def test_missing_file_is_404(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(evidence, "QA_CHECK_SUMMARY", tmp_path / "missing.json")
    assert _client().get("/evidence/qa-check").status_code == 404
