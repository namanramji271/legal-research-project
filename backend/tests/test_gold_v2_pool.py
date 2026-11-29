"""eval/build_pool_v2.py: frozen-file check, chunk mapping, top-5 union, best chunk, refusals (no models)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")

import config  # noqa: E402
from eval import build_pool_v2 as bp  # noqa: E402
from eval import gold_v2_questions as gq  # noqa: E402


@pytest.fixture(scope="module")
def doc() -> dict:
    return gq.validate(gq.load())


def cid(doc_id: str, i: int = 0) -> str:
    return f"{doc_id}_c{i:03d}"


def empty_runs(doc: dict) -> dict:
    return {r: {n["id"]: [] for n in doc["needs"]} for r in bp.RUN_IDS}


def pooled(pool: dict, need: str) -> list[str]:
    return [c["doc_id"] for c in pool["needs"][need]["cases"]]


def test_collapse_keeps_each_cases_first_chunk() -> None:
    ranking = [cid("2001_1_1_2", 3), cid("2001_1_1_2", 0), cid("1999_2_3_4", 1), cid("S_1990_3_50_60", 0)]
    assert bp.collapse(ranking) == [("2001_1_1_2", cid("2001_1_1_2", 3), 1), ("1999_2_3_4", cid("1999_2_3_4", 1), 3),
                                    ("S_1990_3_50_60", cid("S_1990_3_50_60"), 4)]
    with pytest.raises(bp.PoolError, match="not a v2 chunk id"):
        bp.doc_id_of("judgment-7")


def test_pool_is_the_union_of_each_runs_top_5_cases(doc: dict) -> None:
    runs = empty_runs(doc)
    runs[bp.RUN_IDS[0]]["PD01"] = [cid(f"d{i}") for i in range(1, 8)] + [cid("d1", 1)]
    runs[bp.RUN_IDS[5]]["PD01"] = [cid("d1", 2), cid("d1", 3), cid("d9"), cid("d6"), cid("d10"), cid("d11"), cid("d12")]
    pool = bp.build_pool(doc, runs)
    # run 0: d1-d5; run 5: cases d1, d9, d6, d10, d11 (d12 is its 6th case)
    assert pooled(pool, "PD01") == sorted(["d1", "d2", "d3", "d4", "d5", "d9", "d6", "d10", "d11"])
    assert pool["counts"]["rows_per_need"]["PD01"] == 9 and pool["counts"]["total_rows"] == 9
    d6 = next(c for c in pool["needs"]["PD01"]["cases"] if c["doc_id"] == "d6")
    assert d6["top5"] == [{"run": bp.RUN_IDS[5], "case_rank": 3, "chunk_rank": 4}]  # rank 6 in run 0 is not top 5
    assert pooled(pool, "PD02") == [] and pool["counts"]["dev_rows"] == 0


def test_best_chunk_rule(doc: dict) -> None:
    runs = empty_runs(doc)
    runs[bp.RUN_IDS[1]]["H01"] = [cid("x", 7)]              # chunk rank 1, run 1
    runs[bp.RUN_IDS[4]]["H01"] = [cid("x", 2)]              # chunk rank 1, run 4 (later): loses the tie
    runs[bp.RUN_IDS[2]]["H01"] = [cid("y"), cid("y", 9)]    # y best at rank 1 in run 2
    runs[bp.RUN_IDS[3]]["H01"] = [cid("q"), cid("y", 4)]    # y only at rank 2 here
    pool = bp.build_pool(doc, runs)
    best = {c["doc_id"]: c["best_chunk"] for c in pool["needs"]["H01"]["cases"]}
    assert best["x"] == {"chunk_id": cid("x", 7), "headnote": bp.RUN_IDS[1].split("|")[1]}
    assert best["y"]["chunk_id"] == cid("y")
    # an appearance deeper than the top 5 still counts for the best chunk
    runs = empty_runs(doc)
    runs[bp.RUN_IDS[0]]["H01"] = [cid("a", 5)]
    runs[bp.RUN_IDS[23]]["H01"] = [cid(f"o{i}") for i in range(5)] + [cid("a", 1)]  # a is case 6 here
    best = {c["doc_id"]: c["best_chunk"] for c in bp.build_pool(doc, runs)["needs"]["H01"]["cases"]}
    assert best["a"]["chunk_id"] == cid("a", 5)  # rank 1 in run 0 beats rank 6 in run 23


def test_deterministic_and_written_outside_the_repo(doc: dict, tmp_path: Path) -> None:
    runs = empty_runs(doc)
    for k, run_id in enumerate(bp.RUN_IDS):
        for j, need in enumerate(doc["needs"]):
            runs[run_id][need["id"]] = [cid(f"doc{(k + j + i) % 40}", i % 3) for i in range(12)]
    first, second = bp.build_pool(doc, runs), bp.build_pool(doc, json.loads(json.dumps(runs)))
    assert first == second
    meta = {"questions_sha256": "x"}
    a = bp.write_outputs(tmp_path / "a", first, runs, meta)
    b = bp.write_outputs(tmp_path / "b", second, runs, meta)
    assert a["pool"].read_bytes() == b["pool"].read_bytes() and a["runs"].read_bytes() == b["runs"].read_bytes()
    with pytest.raises(bp.PoolError, match="refusing to overwrite"):
        bp.write_outputs(tmp_path / "a", first, runs, meta)
    with pytest.raises(bp.PoolError, match="inside the repository"):
        bp.write_outputs(BACKEND_DIR / "eval" / "gold_v2" / "pool_test", first, runs, meta)
    assert first["counts"]["total_rows"] == first["counts"]["dev_rows"] + first["counts"]["test_rows"]


def test_refuses_missing_runs_or_needs(doc: dict) -> None:
    runs = empty_runs(doc)
    del runs[bp.RUN_IDS[7]]
    with pytest.raises(bp.PoolError, match="runs missing"):
        bp.build_pool(doc, runs)
    runs = empty_runs(doc)
    del runs[bp.RUN_IDS[0]]["G05"]
    with pytest.raises(bp.PoolError, match="results missing"):
        bp.build_pool(doc, runs)
    runs = empty_runs(doc)
    runs["bm25|exclude|other"] = {}
    with pytest.raises(bp.PoolError, match="unexpected"):
        bp.build_pool(doc, runs)


def test_over_limit_is_flagged(doc: dict) -> None:
    runs = empty_runs(doc)
    for need in doc["needs"]:  # 24 runs x 5 distinct cases = 120 per need
        for k, run_id in enumerate(bp.RUN_IDS):
            runs[run_id][need["id"]] = [cid(f"{need['id']}r{k}d{i}") for i in range(5)]
    counts = bp.build_pool(doc, runs)["counts"]
    assert counts["total_rows"] == 30 * 120 and counts["over_limit"]
    lines: list[str] = []
    bp.report(counts, out=lines.append)
    assert lines[-1].startswith("STOP: the pool exceeds 650 rows")
    assert not any("|" in line for line in lines)  # counts only, no run names


def test_check_frozen_compares_with_the_tag(tmp_path: Path) -> None:
    data = gq.QUESTIONS_PATH.read_bytes()
    assert bp.check_frozen(read_tag=lambda tag, path: data)["sha256"] == bp.sha256_bytes(data)
    with pytest.raises(bp.PoolError, match="differs from .* at tag gold-v2-freeze"):
        bp.check_frozen(read_tag=lambda tag, path: data + b" ")
    changed = tmp_path / "questions_v2.json"
    changed.write_bytes(data.replace(b"PD01", b"PD99", 1))
    with pytest.raises(bp.PoolError, match="differs"):
        bp.check_frozen(changed, read_tag=lambda tag, path: data)


def test_real_tag_matches_when_available() -> None:
    try:
        tagged = bp.git_tag_bytes(bp.FREEZE_TAG, bp.QUESTIONS_REPO_PATH)
    except bp.PoolError:
        pytest.skip("tag gold-v2-freeze not fetched in this checkout")
    assert tagged == gq.QUESTIONS_PATH.read_bytes()


def test_run_all_maps_results_to_chunk_ids(doc: dict) -> None:
    records = {h: [{"chunk_id": cid("d1", i), "case_name": "D1", "text": f"{h} text {i}"} for i in range(3)]
               for h in bp.HEADNOTES}
    indexes = {h: bp.ChunkIndex(r) for h, r in records.items()}
    calls = []

    def retrieve(system, headnote, query):
        calls.append((system, headnote, query))
        return [{"case_name": "D1", "chunk_text": f"{headnote} text 2"}, {"case_name": "D1", "chunk_text": f"{headnote} text 0"}]

    runs = bp.run_all(doc, retrieve, indexes)
    assert len(calls) == 24 * 30 and set(runs) == set(bp.RUN_IDS)
    assert runs["minilm|include|plain"]["G01"] == [cid("d1", 2), cid("d1", 0)]
    assert ("bge_m3", "include", gq.needs_by_id(doc)["G01"]["phrasings"]["bns"]) in calls
    with pytest.raises(bp.PoolError, match="does not match any chunk"):
        bp.run_all(doc, lambda s, h, q: [{"case_name": "D1", "chunk_text": "unknown"}], indexes)
    with pytest.raises(bp.PoolError, match="ranked twice"):
        bp.run_all(doc, lambda s, h, q: [{"case_name": "D1", "chunk_text": f"{h} text 1"}] * 2, indexes)
    with pytest.raises(bp.PoolError, match="share case_name and text"):
        bp.ChunkIndex([{"chunk_id": "a_c000", "case_name": "A", "text": "t"}, {"chunk_id": "a_c001", "case_name": "A", "text": "t"}])


def test_production_retriever_switches_corpus_and_restores_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    import bm25_search
    import search

    seen = []

    def fake_bm25(query, n_chunks, stopwords=None):
        seen.append(("bm25", config.SETTINGS.corpus_version, config.SETTINGS.corpus_headnote, n_chunks, bool(stopwords)))
        return []

    def fake_dense(name):
        def run(query, n_results, distance_threshold):
            seen.append((name, config.SETTINGS.corpus_version, config.SETTINGS.corpus_headnote, n_results,
                         distance_threshold))
            return []
        return run

    monkeypatch.setattr(bm25_search, "bm25_search_chunks", fake_bm25)
    monkeypatch.setattr(search, "search_judgments", fake_dense("minilm"))
    monkeypatch.setattr(search, "search_judgments_bge", fake_dense("bge"))
    before = config.SETTINGS
    retrieve = bp.production_retriever()
    for system in bp.SYSTEMS:
        retrieve(system, "include", "q")
    retrieve("bm25", "exclude", "q")
    assert config.SETTINGS is before
    assert seen == [("bm25", "v2", "include", 100, False), ("bm25", "v2", "include", 100, True),
                    ("minilm", "v2", "include", 100, None), ("bge", "v2", "include", 100, None),
                    ("bm25", "v2", "exclude", 100, False)]
    with pytest.raises(bp.PoolError, match="unknown system"):
        retrieve("other", "exclude", "q")
    assert config.SETTINGS is before
