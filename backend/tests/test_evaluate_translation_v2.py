"""eval/evaluate_translation_v2.py: reproduction count, scoring as a lower bound, top-5 overlap (fake runs)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")

from eval import build_pool_v2 as bp  # noqa: E402
from eval import evaluate_translation_v2 as et  # noqa: E402

DOC = {"needs": [
    {"id": "PD05", "family": "PD", "phrasings": {"ipc": "Sections 103 to 105 IPC", "bns": "Sections 41 to 43 BNS"}},
    {"id": "H01", "family": "HOM", "phrasings": {"ipc": "Section 299 IPC", "bns": "Section 100 BNS"}},
]}


def chunks(*docs: str) -> list[str]:
    return [f"{d}_c001" for d in docs] + [f"{docs[0]}_c002"]


def test_overlap_count_and_jaccard() -> None:
    assert et.overlap(["a", "b", "c", "d", "e"], ["a", "b", "c", "d", "e"]) == (5, 1.0)
    assert et.overlap(["a", "b", "c", "d", "e"], ["a", "b", "x", "y", "z"]) == (2, pytest.approx(2 / 8))
    assert et.overlap([], []) == (0, 1.0)


def test_top_cases_collapse_chunks_to_cases() -> None:
    assert et.top_cases(["d1_c003", "d1_c001", "d2_c000", "d3_c000"], k=2) == ["d1", "d2"]


def test_reproduce_counts_matches() -> None:
    stored = {et.run_id(s, p): {n["id"]: chunks("d1", "d2") for n in DOC["needs"]}
              for s in bp.SYSTEMS for p in ("ipc", "bns")}

    def run(system: str, query: str) -> list[str]:
        if system == "minilm" and query == "Section 100 BNS":
            return chunks("d2", "d1")  # same cases, different order
        if system == "bge_m3" and query == "Section 299 IPC":
            return chunks("d1", "d2") + ["d2_c009"]  # same top-5 cases, different chunk list
        return chunks("d1", "d2")

    rep = et.reproduce(DOC, stored, run)
    assert rep["total"] == 16
    assert rep["top5_identical"] == 15 and rep["chunks_identical"] == 14
    assert rep["per_run"]["minilm|exclude|bns"]["top5_differs"] == ["H01"]


def test_translated_runs_use_the_translated_query() -> None:
    seen = []
    runs, info = et.translated_runs(DOC, lambda system, query: seen.append(query) or chunks("d1"))
    assert set(seen) == {"Sections 103 to 105 IPC", "Section 299 IPC"}
    assert info["H01"] == {"query": "Section 299 IPC", "translations": [("100", "299")]}
    assert set(runs) == set(bp.SYSTEMS)


def test_scores_count_unjudged_cases_as_zero_and_report_judged5() -> None:
    qrels = {"PD05": {"a": 2, "b": 1}, "H01": {"a": 2}}
    top = {"bm25": {"ipc": {"PD05": ["a", "b"], "H01": ["a"]},
                    "bns": {"PD05": ["b", "a"], "H01": ["a"]},
                    "bns_translated": {"PD05": ["x", "a"], "H01": ["a"]}}}
    out = et.score_judged(top, qrels, needs=("PD05", "H01"))["bm25"]
    assert out["ipc"]["per_need"]["PD05"]["ndcg5"] == pytest.approx(1.0)
    assert out["bns_translated"]["per_need"]["PD05"]["judged5"] == pytest.approx(0.5)
    assert out["bns_translated"]["per_need"]["PD05"]["ndcg5"] < out["bns"]["per_need"]["PD05"]["ndcg5"]
    assert out["bns_translated"]["mean_judged5"] == pytest.approx(0.75)


def test_consistency_per_family() -> None:
    top = {"bm25": {"ipc": {"PD05": list("abcde"), "H01": list("abcde")},
                    "bns": {"PD05": list("vwxyz"), "H01": list("abcde")},
                    "bns_translated": {"PD05": list("abcde"), "H01": list("abcde")}}}
    cons = et.consistency(DOC, top)["bm25"]
    assert cons["summary"]["all"]["untranslated"]["mean_count"] == pytest.approx(2.5)
    assert cons["summary"]["all"]["translated"]["identical_top5"] == 2
    assert cons["summary"]["PD"]["untranslated"]["mean_count"] == 0


def test_describe_difference() -> None:
    assert et.describe_difference("Section 299 IPC", "Section 299 IPC") == "identical"
    assert et.describe_difference("clause (c) of Section 300 IPC", "clause Thirdly of Section 300 IPC") == (
        "'(c)' vs 'Thirdly'")
