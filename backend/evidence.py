"""Read-only evidence for the app's "why can I trust this" popovers (shape-plan D7).

GET /evidence/qa-check returns backend/eval/results/qa_check_v2_summary.json as it is: the
committed per-question pass/fail summary of the QA check v2 (counts only, no question or answer
text). Public like /landing/showcase: no auth, no parameters, never calls Gemini."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException

QA_CHECK_SUMMARY = Path(__file__).parent / "eval" / "results" / "qa_check_v2_summary.json"

router = APIRouter()


@router.get("/evidence/qa-check")
def qa_check() -> dict:
    try:
        return json.loads(QA_CHECK_SUMMARY.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail="QA check summary not found") from error
