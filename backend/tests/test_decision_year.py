"""Shown years are decision years (decision_year.py); the corpus year, the Gemini prompt and the
citation's report-volume year are unchanged. No Gemini, no local-only data (fixtures only)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import decision_year  # noqa: E402
import mapping_detail  # noqa: E402
import qa  # noqa: E402

# Decided in December, printed in the next year's volume: year (volume) 1962, decided 1961.
LATE = {"case_name": "X versus Y [1962] 2 S.C.R. 775", "title": "X versus Y", "year": 1962,
        "decision_date": "04-12-1961", "ipc_sections": ["302"], "court": "Supreme Court"}
SAME = {"case_name": "P versus Q [1990] 1 S.C.R. 12", "title": "P versus Q", "year": 1990,
        "decision_date": "01-02-1990", "ipc_sections": ["302"], "court": "Supreme Court"}


def test_decision_year_reads_the_date_then_falls_back():
    assert decision_year.decision_year(LATE) == 1961
    assert decision_year.decision_year({"year": 2001, "decision_date": None}) == 2001
    assert decision_year.decision_year({"year": "2001", "decision_date": "not a date"}) == 2001
    assert decision_year.decision_year({}) is None


def test_years_by_case_from_a_judgments_file(tmp_path, monkeypatch):
    path = tmp_path / "judgments.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in (LATE, SAME)) + "\n", encoding="utf-8")

    class Paths:
        judgments = path

    monkeypatch.setattr(decision_year.config, "corpus_paths", lambda *a, **k: Paths)
    assert decision_year.years_by_case() == {LATE["case_name"]: 1961, SAME["case_name"]: 1990}


def test_with_decision_year_changes_only_known_cases():
    results = [{"case_name": LATE["case_name"], "year": 1962}, {"case_name": "unknown", "year": 2000}]
    decision_year.with_decision_year(results, {LATE["case_name"]: 1961})
    assert [r["year"] for r in results] == [1961, 2000]
    # The report-volume year inside the citation stays as printed.
    assert results[0]["case_name"].endswith("[1962] 2 S.C.R. 775")


def test_mapping_cases_use_the_decision_year():
    cases = mapping_detail.cases_for_ipc("302", (LATE, SAME))
    assert cases["year_range"] == [1961, 1990]
    assert cases["by_year"] == [{"year": 1961, "count": 1}, {"year": 1990, "count": 1}]
    assert {c["case_name"]: c["year"] for c in cases["top"]}[LATE["case_name"]] == 1961


def test_ask_source_details_show_the_decision_year_but_the_prompt_does_not_change(monkeypatch):
    chunk = {**LATE, "snippet": "s", "chunk_text": "text"}
    prompt_before = qa.build_prompt("q", [dict(chunk)])
    monkeypatch.setattr(qa, "years_by_case", lambda: {LATE["case_name"]: 1961})
    assert qa.source_details([chunk])[0]["year"] == 1961
    assert qa.build_prompt("q", [dict(chunk)]) == prompt_before
    assert "(Supreme Court, 1962)" in prompt_before  # the prompt (and its cache key) keeps the corpus year
