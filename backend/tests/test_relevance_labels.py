"""/search relevance labels: BM25 score relative to the query's top result (a UI cue, not a
metric). Retrieval and the badge searches are monkeypatched; no index, no network."""

from __future__ import annotations

import dataclasses
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import config  # noqa: E402
import explainability  # noqa: E402
import search  # noqa: E402
from explainability import MODERATE_MATCH, STRONG_MATCH, WEAK_MATCH, relevance_label  # noqa: E402


def test_thresholds_are_the_documented_rule() -> None:
    assert (explainability.STRONG_MATCH_MIN_RATIO, explainability.MODERATE_MATCH_MIN_RATIO) == (0.85, 0.60)


@pytest.mark.parametrize("score, label", [
    (20.0, STRONG_MATCH),   # the top result itself
    (17.0, STRONG_MATCH),   # exactly 0.85 x top
    (16.99, MODERATE_MATCH),
    (12.0, MODERATE_MATCH),  # exactly 0.60 x top
    (11.99, WEAK_MATCH),
    (0.5, WEAK_MATCH),
])
def test_label_boundaries(score: float, label: str) -> None:
    assert relevance_label(score, 20.0) == label


@pytest.mark.parametrize("score, top", [(None, 20.0), (5.0, None), (0.0, 0.0), (1.0, -1.0)])
def test_without_usable_scores_the_label_is_neutral(score, top) -> None:
    assert relevance_label(score, top) == MODERATE_MATCH


def _case(name: str, score: float | None) -> dict:
    case = {"case_name": name, "court": "SC", "year": 2000, "ipc_sections": ["302"],
            "snippet": "private defence", "chunk_text": "private defence of the body"}
    if score is not None:
        case["score"] = score
    return case


@pytest.fixture
def route(monkeypatch: pytest.MonkeyPatch):
    def run(scores: dict[str, float | None], *, dense=(), bm25=(), retriever="bm25", badge_fails=False):
        monkeypatch.setattr(config, "SETTINGS", dataclasses.replace(config.SETTINGS, retriever=retriever))
        monkeypatch.setattr(search, "retrieve_cases", lambda q, n: [_case(k, v) for k, v in scores.items()])
        if badge_fails:
            def broken(*_a, **_k):
                raise RuntimeError("badge search down")
            monkeypatch.setattr(search, "bm25_search", broken)
        else:
            monkeypatch.setattr(search, "bm25_search", lambda q, n_results: [{"case_name": c} for c in bm25])
        monkeypatch.setattr(search, "search_judgments", lambda q, n: [{"case_name": c} for c in dense])
        return {r["case_name"]: r for r in search.search(q="private defence", n_results=len(scores), user=None)}
    return run


def test_labels_follow_score_not_method_agreement(route) -> None:
    # "low" is found by both methods but scores low; "top" is found by neither but scores highest.
    results = route({"top": 24.0, "near": 21.0, "mid": 15.0, "low": 9.0}, dense=["low"], bm25=["low", "mid"])
    assert {k: r["relevance_label"] for k, r in results.items()} == {
        "top": STRONG_MATCH, "near": STRONG_MATCH, "mid": MODERATE_MATCH, "low": WEAK_MATCH}
    # Agreement still drives the method badge only.
    assert results["low"]["matched_methods"] == ["dense", "bm25"] and results["top"]["matched_methods"] == []
    assert all("score" not in r for r in results.values())


def test_first_result_is_always_strong(route) -> None:
    for scores in ({"a": 8.3, "b": 8.0}, {"a": 29.7, "b": 3.0, "c": 1.0}, {"a": 0.4}):
        first = next(iter(route(scores).values()))
        assert first["relevance_label"] == STRONG_MATCH


def test_labels_survive_a_badge_failure(route) -> None:
    results = route({"a": 20.0, "b": 13.0, "c": 5.0}, badge_fails=True)
    assert [r["relevance_label"] for r in results.values()] == [STRONG_MATCH, MODERATE_MATCH, WEAK_MATCH]
    assert results["a"]["matched_methods"] == ["bm25"]


@pytest.mark.parametrize("retriever", ["dense", "hybrid"])
def test_non_bm25_retrievers_get_the_neutral_label(route, retriever: str) -> None:
    results = route({"a": None, "b": None}, retriever=retriever)
    assert {r["relevance_label"] for r in results.values()} == {MODERATE_MATCH}
