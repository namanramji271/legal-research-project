"""eval/build_judging_sheet_v2.py: columns, seeded order, assignment, dropdowns, Unicode, truncation."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")

from openpyxl import load_workbook  # noqa: E402

from eval import build_judging_sheet_v2 as bs  # noqa: E402
from eval import build_pool_v2 as bp  # noqa: E402
from eval import gold_v2_questions as gq  # noqa: E402

UNICODE = "Section 103(1) Bharatiya Nyaya Sanhitā — ₹500 fine; धारा 302 भारतीय दंड संहिता; “quoted”"


@pytest.fixture(scope="module")
def doc() -> dict:
    return gq.validate(gq.load())


def fixture_inputs(doc: dict, cases_per_need: int = 3, long_headnote: bool = False) -> tuple:
    """A pool of `cases_per_need` cases per need, with judgments and best chunks for them."""
    pool = {"questions_sha256": "q-sha", "needs": {}, "counts": {}}
    judgments, chunks = {}, {}
    for k, need in enumerate(doc["needs"]):
        cases = []
        for i in range(cases_per_need):
            doc_id = f"20{k:02d}_1_{i}_9"
            headnote = ("H" * 40_000) if long_headnote and i == 0 else f"HELD: {UNICODE} ({doc_id})\x0b"
            judgments[doc_id] = {"doc_id": doc_id, "title": f"STATE versus PARTY {doc_id} {UNICODE}",
                                 "citation": f"[20{k:02d}] 1 S.C.R. {i}", "year": 2000 + k, "headnote": headnote,
                                 "full_text": f"Judgment body {UNICODE}", "type": "distractor", "tier": "stage4_302"}
            headnote_variant = "include" if i % 2 else "exclude"
            chunks[(headnote_variant, f"{doc_id}_c00{i}")] = f"chunk text {UNICODE} {doc_id}"
            cases.append({"doc_id": doc_id, "best_chunk": {"chunk_id": f"{doc_id}_c00{i}", "headnote": headnote_variant},
                          "top5": [{"run": "bge_m3|exclude|ipc", "case_rank": 1, "chunk_rank": 1}]})
        pool["needs"][need["id"]] = {"split": need["split"], "cases": cases}
    total = cases_per_need * len(doc["needs"])
    pool["counts"] = {"total_rows": total}
    return pool, judgments, chunks


def build(tmp_path: Path, doc: dict, **kwargs) -> dict:
    pool, judgments, chunks = fixture_inputs(doc, **kwargs)
    return bs.build_sheets(tmp_path / "out", doc, pool, "pool-sha", judgments, chunks, "q-sha")


def read_rows(path: Path) -> tuple[list[str], list[dict]]:
    ws = load_workbook(path)["judging"]
    values = list(ws.iter_rows(values_only=True))
    header = list(values[0])
    return header, [dict(zip(header, v)) for v in values[1:]]


def test_columns_and_no_system_rank_or_type(tmp_path: Path, doc: dict) -> None:
    result = build(tmp_path, doc)
    for path in result["files"].values():
        header, rows = read_rows(Path(path))
        assert header == list(bs.COLUMNS)
        text = " ".join(str(v) for r in rows for v in r.values())
        for hidden in ("bm25", "minilm", "bge", "distractor", "stage4", "case_rank", "chunk_rank", "exclude|"):
            assert hidden not in text.lower()
        assert all(r["relevance_A"] is None and r["relevance_B"] is None for r in rows)
        about = dict(load_workbook(path)["about"].iter_rows(values_only=True))
        assert not any(h in str(about).lower() for h in ("bm25", "minilm", "bge"))


def test_unicode_round_trips_and_control_characters_are_removed(tmp_path: Path, doc: dict) -> None:
    result = build(tmp_path, doc)
    _header, rows = read_rows(Path(result["files"]["venkatesh"]))
    first = rows[0]
    assert UNICODE in first["title"] and UNICODE in first["headnote"] and UNICODE in first["best_chunk"]
    assert "\x0b" not in first["headnote"] and result["control_characters_removed"] == result["rows"]
    full = (tmp_path / "out" / "fulltext" / f"{rows[0]['headnote'].split('fulltext/')[1].split('.txt')[0]}.txt")
    assert UNICODE in full.read_text(encoding="utf-8")


def test_seeded_order_and_row_ids(tmp_path: Path, doc: dict) -> None:
    pool, _j, _c = fixture_inputs(doc)
    order = bs.sheet_order(doc, pool)
    assert order == bs.sheet_order(doc, pool)
    reordered = {**pool, "needs": {k: {**v, "cases": list(reversed(v["cases"]))} for k, v in reversed(pool["needs"].items())}}
    assert bs.sheet_order(doc, reordered) == order  # independent of input order
    needs_in_order = list(dict.fromkeys(n for n, _ in order))
    assert needs_in_order == bs.need_order(doc) and sorted(needs_in_order) != needs_in_order
    assert [n for n, _ in order] == [n for n in needs_in_order for _ in range(3)]  # grouped by need
    result = build(tmp_path, doc)
    rows = [r for p in result["files"].values() for r in read_rows(Path(p))[1]]
    by_id = {r["row_id"]: r for r in rows}
    assert sorted(by_id) == [f"R{i:04d}" for i in range(1, len(order) + 1)]
    assert [by_id[f"R{i:04d}"]["need_id"] for i in range(1, len(order) + 1)] == [n for n, _ in order]


def test_assignment_shared_and_alternating(tmp_path: Path, doc: dict) -> None:
    plan = bs.assign(doc)
    split = {n["id"]: n["split"] for n in doc["needs"]}
    assert plan["shared"] == [n for n in plan["need_order"] if split[n] == "test"][:3]
    rest = [n for n in plan["need_order"] if n not in plan["shared"]]
    assert [plan["owner"][n] for n in rest] == [bs.ANNOTATORS[i % 2] for i in range(len(rest))]
    for a in bs.ANNOTATORS:
        assert plan["needs"][a] == [n for n in plan["need_order"] if n in plan["shared"] or plan["owner"].get(n) == a]
    assert set(plan["needs"]["venkatesh"]) & set(plan["needs"]["naman"]) == set(plan["shared"])
    assert set(plan["needs"]["venkatesh"]) | set(plan["needs"]["naman"]) == set(split)
    result = build(tmp_path, doc)
    for a, path in result["files"].items():
        _h, rows = read_rows(Path(path))
        assert list(dict.fromkeys(r["need_id"] for r in rows)) == plan["needs"][a]
        assert result["per_person"][a]["rows"] == len(rows) == 3 * len(plan["needs"][a])
        assert result["per_person"][a]["shared_rows"] == 9


def test_dropdowns(tmp_path: Path, doc: dict) -> None:
    result = build(tmp_path, doc)
    ws = load_workbook(result["files"]["naman"])["judging"]
    letters = {c: ws.cell(row=1, column=i).column_letter for i, c in enumerate(bs.COLUMNS, start=1)}
    last = ws.max_row
    validations = {dv.formula1: {str(r) for r in dv.sqref.ranges} for dv in ws.data_validations.dataValidation}
    assert validations['"0,1,2"'] == {f"{letters['relevance_A']}2:{letters['relevance_A']}{last}",
                                      f"{letters['relevance_B']}2:{letters['relevance_B']}{last}"}
    assert validations['"yes,no"'] == {f"{letters['needed_full_text_A']}2:{letters['needed_full_text_A']}{last}"}


def test_long_headnote_is_truncated_with_marker(tmp_path: Path, doc: dict) -> None:
    result = build(tmp_path, doc, long_headnote=True)
    rows = [r for p in result["files"].values() for r in read_rows(Path(p))[1]]
    long_rows = [r for r in rows if "H" * 100 in r["headnote"]]
    assert long_rows and all(r["headnote"].endswith(bs.TRUNCATION_MARKER) for r in long_rows)
    assert all(len(r["headnote"]) <= 32_767 for r in rows)
    assert all(r["headnote"].startswith("Full text: fulltext/") for r in rows)


def test_refusals(tmp_path: Path, doc: dict) -> None:
    pool, judgments, chunks = fixture_inputs(doc)
    with pytest.raises(bs.SheetError, match="different questions"):
        bs.build_sheets(tmp_path / "a", doc, pool, "p", judgments, chunks, "other-sha")
    over = {**pool, "counts": {"total_rows": 651}}
    with pytest.raises(bs.SheetError, match="651 rows"):
        bs.build_sheets(tmp_path / "a", doc, over, "p", judgments, chunks, "q-sha")
    with pytest.raises(bs.SheetError, match="inside the repository"):
        bs.build_sheets(BACKEND_DIR / "eval" / "gold_v2" / "sheet_test", doc, pool, "p", judgments, chunks, "q-sha")
    bs.build_sheets(tmp_path / "a", doc, pool, "p", judgments, chunks, "q-sha")
    with pytest.raises(bs.SheetError, match="refusing to overwrite"):
        bs.build_sheets(tmp_path / "a", doc, pool, "p", judgments, chunks, "q-sha")
    missing = dict(chunks)
    missing.pop(next(iter(missing)))
    with pytest.raises(bs.SheetError, match="not in the chunk file"):
        bs.build_sheets(tmp_path / "b", doc, pool, "p", judgments, missing, "q-sha")


def test_sheet_reads_a_real_pool_shape(tmp_path: Path, doc: dict) -> None:
    """A pool written by build_pool_v2 has the fields the sheet builder reads."""
    runs = {r: {n["id"]: [] for n in doc["needs"]} for r in bp.RUN_IDS}
    runs[bp.RUN_IDS[0]]["PD01"] = ["2001_1_1_2_c000"]
    pool = {**bp.build_pool(doc, runs), "questions_sha256": "q-sha"}
    judgments = {"2001_1_1_2": {"doc_id": "2001_1_1_2", "title": "T", "citation": "C", "year": 2001,
                                "headnote": "HELD: x", "full_text": "body"}}
    chunks = {("exclude", "2001_1_1_2_c000"): "chunk"}
    result = bs.build_sheets(tmp_path / "out", doc, pool, "p", judgments, chunks, "q-sha")
    assert result["rows"] == 1


def test_test_split_only_keeps_full_build_order_and_needs_approval(tmp_path: Path, doc: dict) -> None:
    """--split test (Deviations, 2026-11-29): test needs only, same orders as a full build, 650 cap unless approved."""
    pool, judgments, chunks = fixture_inputs(doc)
    split = {n["id"]: n["split"] for n in doc["needs"]}
    full = bs.sheet_order(doc, pool)
    only = bs.sheet_order(doc, pool, split="test")
    assert only == [(n, d) for n, d in full if split[n] == "test"] and len(only) == 3 * 24
    plan = bs.assign(doc, only="test")
    assert plan["need_order"] == [n for n in bs.need_order(doc) if split[n] == "test"]
    assert plan["shared"] == bs.assign(doc)["shared"]
    rest = [n for n in plan["need_order"] if n not in plan["shared"]]
    assert [plan["owner"][n] for n in rest] == [bs.ANNOTATORS[i % 2] for i in range(len(rest))]
    result = bs.build_sheets(tmp_path / "t", doc, pool, "p", judgments, chunks, "q-sha", "test")
    rows = [r for p in result["files"].values() for r in read_rows(Path(p))[1]]
    assert {r["need_id"] for r in rows} == {n for n in split if split[n] == "test"}
    assert sorted({r["row_id"] for r in rows}) == [f"R{i:04d}" for i in range(1, 73)]
    with pytest.raises(bs.SheetError, match="unknown split"):
        bs.sheet_order(doc, pool, split="other")
    big, judgments, chunks = fixture_inputs(doc, cases_per_need=28)  # 24 test needs x 28 = 672 rows
    with pytest.raises(bs.SheetError, match="672 rows"):
        bs.build_sheets(tmp_path / "u", doc, big, "p", judgments, chunks, "q-sha", "test")
    with pytest.raises(bs.SheetError, match="approved: 671"):
        bs.build_sheets(tmp_path / "u", doc, big, "p", judgments, chunks, "q-sha", "test", approved_rows=671)
    assert bs.build_sheets(tmp_path / "u", doc, big, "p", judgments, chunks, "q-sha", "test",
                           approved_rows=672)["rows"] == 672
