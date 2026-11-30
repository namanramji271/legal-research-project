"""eval/score_gold_v2.py: metrics, statistics, refusals, and an end-to-end run on fake sheets and runs."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")

from openpyxl import Workbook  # noqa: E402

from eval import check_labels_v2 as cl  # noqa: E402
from eval import gold_v2_questions as gq  # noqa: E402
from eval import score_gold_v2 as ss  # noqa: E402
from eval.build_judging_sheet_v2 import COLUMNS  # noqa: E402
from eval.build_pool_v2 import RUN_IDS  # noqa: E402

# Real need ids so check_needs passes: PD05 shared, H02 venkatesh, H04 naman (H04 has no grade 2).
ROW_MAP = {
    "shared": ["PD05"],
    "owner": {"H02": "venkatesh", "H04": "naman"},
    "rows": ([{"row_id": f"R000{i}", "need_id": "PD05", "doc_id": f"d{i}"} for i in range(1, 5)]
             + [{"row_id": f"R000{i}", "need_id": "H02", "doc_id": f"d{i}"} for i in range(5, 8)]
             + [{"row_id": f"R000{i}", "need_id": "H04", "doc_id": f"d{i}"} for i in range(8, 10)]),
}
GRADES = {
    "venkatesh": {"R0001": 2, "R0002": 1, "R0003": 0, "R0004": 2, "R0005": 2, "R0006": 0, "R0007": 1},
    "naman": {"R0001": 2, "R0002": 2, "R0003": 0, "R0004": 1, "R0008": 1, "R0009": 0},
}
DOC_TYPES = {f"d{i}": ("distractor" if i == 3 else "in_scope") for i in range(1, 10)}
NEED_DOCS = {"PD05": ["d1", "d2", "d3", "d4"], "H02": ["d5", "d6", "d7"], "H04": ["d8", "d9"]}


def fake_runs() -> dict:
    """Every run ranks each need's pooled cases; BGE-M3 runs reverse the order. Chunks repeat a case to
    check case collapse."""
    runs = {}
    for r in RUN_IDS:
        runs[r] = {}
        for need, docs in NEED_DOCS.items():
            order = list(reversed(docs)) if r.startswith("bge_m3") else docs
            runs[r][need] = [f"{order[0]}_c001"] + [f"{d}_c002" for d in order]
    return runs


def write_inputs(tmp_path: Path, grades: dict = GRADES) -> Path:
    runs_bytes = json.dumps({"questions_sha256": ss.FROZEN_QUESTIONS_SHA256, "runs": fake_runs()}).encode()
    pool_bytes = json.dumps({"runs_sha256": hashlib.sha256(runs_bytes).hexdigest()}).encode()
    (tmp_path / "runs_v2.json").write_bytes(runs_bytes)
    (tmp_path / "pool_v2.json").write_bytes(pool_bytes)
    row_map = {**ROW_MAP, "pool_sha256": hashlib.sha256(pool_bytes).hexdigest()}
    (tmp_path / "sheet_rows_v2.json").write_text(json.dumps(row_map), encoding="utf-8")
    for annotator in ("venkatesh", "naman"):
        wb = Workbook()
        ws = wb.active
        ws.title = "judging"
        ws.append(list(COLUMNS))
        for r in cl.expected_rows(row_map, annotator):
            values = {"row_id": r["row_id"], "need_id": r["need_id"], "title": r["doc_id"],
                      "relevance_A": grades[annotator].get(r["row_id"])}
            ws.append([values.get(c) for c in COLUMNS])
        wb.save(cl.sheet_path(tmp_path, annotator))
    return tmp_path


def adjudication(tmp_path: Path) -> Path:
    path = tmp_path / "adjudication.csv"
    path.write_text("row_id,final_grade,reason\nR0002,2,decided\nR0004,2,decided\n", encoding="utf-8")
    return path


@pytest.fixture()
def doc() -> dict:
    return gq.validate(gq.load())


# ---------------------------------------------------------------- metrics

def test_ndcg5_hand_computed():
    grades = {"a": 2, "b": 1, "c": 0, "d": 2, "e": 1, "f": 0, "g": 2}
    ranked = ["c", "a", "e", "b", "d"]  # gains 0, 2, 1, 1, 2
    dcg = 2 / math.log2(3) + 1 / math.log2(4) + 1 / math.log2(5) + 2 / math.log2(6)
    ideal = 2 / math.log2(2) + 2 / math.log2(3) + 2 / math.log2(4) + 1 / math.log2(5) + 1 / math.log2(6)
    assert ss.ndcg_at_k(ranked, grades, 5) == pytest.approx(dcg / ideal)
    assert ss.ndcg_at_k(ranked, grades, 5) == pytest.approx(0.58398, abs=1e-5)
    assert ss.ndcg_at_k(["a", "d", "g", "b", "e"], grades, 5) == pytest.approx(1.0)
    assert ss.ndcg_at_k(["x"], {"x": 0}, 5) is None


def test_precision_mrr_recall_judged():
    grades = {"a": 2, "b": 1, "c": 0, "d": 2}
    ranked = ["c", "b", "a", "x"]  # x unjudged, short list
    assert ss.precision_at_k(ranked, grades, 5, 2) == pytest.approx(1 / 5)
    assert ss.precision_at_k(ranked, grades, 5, 1) == pytest.approx(2 / 5)
    assert ss.mrr_at_k(ranked, grades, 5) == pytest.approx(1 / 3)
    assert ss.mrr_at_k(["c", "b"], grades, 5) == 0.0
    assert ss.recall_at_k(ranked, grades, 5) == pytest.approx(1 / 2)
    assert ss.judged_at_k(ranked, grades, 10) == pytest.approx(3 / 4)


# ---------------------------------------------------------------- statistics

def test_holm():
    assert ss.holm([0.01, 0.04, 0.03, 0.2]) == pytest.approx([0.04, 0.09, 0.09, 0.2])
    assert ss.holm([0.5, 0.6]) == pytest.approx([1.0, 1.0])


def test_sign_flip_matches_exact_p():
    # All 5 differences positive: exactly 2 of 32 sign patterns are as extreme -> p = 0.0625.
    p = ss.sign_flip_p([1.0] * 5, n_flips=100_000, seed=ss.SEED)
    assert p == pytest.approx(0.0625, abs=0.003)
    assert ss.sign_flip_p([1.0] * 5) == p  # same seed, same answer
    assert ss.sign_flip_p([0.0, 0.0, 0.0], n_flips=1000) == 1.0


def test_comparison_family():
    specs = ss.comparisons()
    assert specs[0]["a"] == "bge_m3|exclude|ipc" and specs[0]["b"] == "bm25_stopwords|exclude|ipc"
    assert specs[0]["metric"] == "ndcg5" and specs[0]["role"] == "primary"
    secondary = [s for s in specs if s["role"] == "secondary"]
    assert len(secondary) == 16
    assert all(s["a"] in RUN_IDS and s["b"] in RUN_IDS for s in specs)


# ---------------------------------------------------------------- refusals

def test_needs_refused(doc):
    with pytest.raises(ss.ScoreError, match=r"dev needs are never scored \['PD03'\]"):
        ss.check_needs(["PD03", "H02"], doc, ["H02"])
    with pytest.raises(ss.ScoreError, match=r"unknown needs \['ZZ9'\]"):
        ss.check_needs(["ZZ9"], doc, [])
    with pytest.raises(ss.ScoreError, match=r"not fully judged \['H04'\]"):
        ss.check_needs(["H02", "H04"], doc, ["H02"])
    ss.check_needs(["H02"], doc, ["H02"])
    with pytest.raises(ss.ScoreError, match="listed twice"):
        ss.parse_needs("H02,H02")


def test_ungraded_top5_case_stops():
    runs = fake_runs()
    runs["minilm|include|bns"]["H02"].insert(0, "d99_c001")
    qrels = {"H02": {"d5": 2, "d6": 0, "d7": 1}}
    with pytest.raises(ss.ScoreError, match=re.escape("minilm|include|bns H02 d99")):
        ss.score(["H02"], qrels, runs, DOC_TYPES)


def test_score_excludes_need_without_grade_2():
    qrels = {"PD05": {"d1": 2, "d2": 2, "d3": 0, "d4": 2}, "H02": {"d5": 2, "d6": 0, "d7": 1},
             "H04": {"d8": 1, "d9": 0}}
    result = ss.score(["PD05", "H02", "H04"], qrels, fake_runs(), DOC_TYPES)
    assert result["excluded_no_strict_relevant"] == ["H04"]
    assert result["subset"]["needs_scored"] == ["PD05", "H02"]
    bm25 = result["runs"]["bm25_stopwords|exclude|ipc"]["per_need"]
    # PD05 order d1, d2, d3, d4: gains 2, 2, 0, 2; ideal 2, 2, 2, 0.
    dcg = 2 + 2 / math.log2(3) + 2 / math.log2(5)
    ideal = 2 + 2 / math.log2(3) + 2 / math.log2(4)
    assert bm25["PD05"]["ndcg5"] == pytest.approx(dcg / ideal)
    assert bm25["PD05"]["distractors5"] == 1.0
    assert bm25["PD05"]["strict_p5"] == pytest.approx(3 / 5)
    primary = result["primary"]
    assert set(primary["per_need_diff"]) == {"PD05", "H02"}
    assert primary["mean_diff"] == pytest.approx(sum(primary["per_need_diff"].values()) / 2)
    assert len(result["secondary"]) == 16 and all("p_holm" in c for c in result["secondary"])


# ---------------------------------------------------------------- end to end

def test_cli_requires_adjudication_then_scores(tmp_path, monkeypatch, capsys):
    write_inputs(tmp_path)
    monkeypatch.setattr(ss, "load_doc_types", lambda: DOC_TYPES)
    out = tmp_path / "results"
    base = ["--needs", "PD05,H02,H04", "--in-dir", str(tmp_path), "--out-dir", str(out)]
    assert ss.main(base) == 1
    assert "2 shared disagreements have no adjudicated grade" in capsys.readouterr().err
    assert not out.exists()
    assert ss.main(base + ["--adjudication", str(adjudication(tmp_path))]) == 0
    printed = capsys.readouterr().out
    assert "n = 2 needs is small" in printed
    data = json.loads((out / "scores_v2.json").read_text(encoding="utf-8"))
    assert data["subset"]["needs_requested"] == ["PD05", "H02", "H04"]
    assert data["subset"]["reason"] == ss.DEFAULT_REASON
    assert data["excluded_no_strict_relevant"] == ["H04"]
    md = (out / "scores_v2.md").read_text(encoding="utf-8")
    assert "**Subset:**" in md and "headnote exclude, IPC phrasing, graded nDCG@5" in md
    assert "| bge_m3\\|exclude\\|ipc |" in md and "| bge_m3|exclude|ipc |" not in md  # escaped table cells
    tables, current = [], []  # every row of a table has as many cells as its header
    for line in md.splitlines() + [""]:
        if line.startswith("|"):
            current.append(line.replace("\\|", "").count("|"))
        elif current:
            tables.append(current)
            current = []
    assert len(tables) == 6 and all(len(set(t)) == 1 for t in tables)
    assert ss.main(base + ["--adjudication", str(adjudication(tmp_path))]) == 1  # no silent overwrite
    assert "refusing to overwrite" in capsys.readouterr().err


def test_cli_refuses_dev_and_partly_judged(tmp_path, monkeypatch, capsys):
    grades = {"venkatesh": {**GRADES["venkatesh"], "R0007": None}, "naman": GRADES["naman"]}
    write_inputs(tmp_path, grades)
    monkeypatch.setattr(ss, "load_doc_types", lambda: DOC_TYPES)
    common = ["--in-dir", str(tmp_path), "--out-dir", str(tmp_path / "results")]
    assert ss.main(["--needs", "PD05,PD03"] + common) == 1
    assert "dev needs are never scored ['PD03']" in capsys.readouterr().err
    assert ss.main(["--needs", "PD05,H02"] + common) == 1
    assert "not fully judged ['H02']" in capsys.readouterr().err
