"""eval/check_labels_v2.py: sheet shape, blanks, coverage, kappa, adjudication."""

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

from openpyxl import Workbook  # noqa: E402

from eval import check_labels_v2 as cl  # noqa: E402
from eval.build_judging_sheet_v2 import COLUMNS  # noqa: E402

# A tiny sheet set: shared need S1 (4 rows), V1 owned by venkatesh (3 rows), N1 owned by naman (2 rows).
ROW_MAP = {
    "shared": ["S1"],
    "owner": {"V1": "venkatesh", "N1": "naman"},
    "rows": ([{"row_id": f"R000{i}", "need_id": "S1", "doc_id": f"d{i}"} for i in range(1, 5)]
             + [{"row_id": f"R000{i}", "need_id": "V1", "doc_id": f"d{i}"} for i in range(5, 8)]
             + [{"row_id": f"R000{i}", "need_id": "N1", "doc_id": f"d{i}"} for i in range(8, 10)]),
}
FULL = {
    "venkatesh": {"R0001": 2, "R0002": 1, "R0003": 0, "R0004": 2, "R0005": 2, "R0006": 0, "R0007": 1},
    "naman": {"R0001": 2, "R0002": 2, "R0003": 0, "R0004": 1, "R0008": 1, "R0009": 0},
}


def write_sheet(path: Path, annotator: str, grades: dict, rows: list | None = None, header=COLUMNS) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "judging"
    ws.append(list(header))
    for r in rows if rows is not None else cl.expected_rows(ROW_MAP, annotator):
        values = {"row_id": r["row_id"], "need_id": r["need_id"], "title": f"Case {r['doc_id']}",
                  "relevance_A": grades.get(r["row_id"]), "notes_A": "unsure" if r["row_id"] == "R0002" else None}
        ws.append([values.get(c) for c in COLUMNS])
    wb.save(path)


def make_dir(tmp_path: Path, grades: dict = FULL) -> Path:
    (tmp_path / "sheet_rows_v2.json").write_text(json.dumps(ROW_MAP), encoding="utf-8")
    for annotator in ("venkatesh", "naman"):
        write_sheet(cl.sheet_path(tmp_path, annotator), annotator, grades[annotator])
    return tmp_path


def write_adjudication(path: Path, lines: list[str]) -> Path:
    path.write_text("row_id,final_grade,reason\n" + "".join(f"{x}\n" for x in lines), encoding="utf-8")
    return path


def test_full_sheets_load_with_grades(tmp_path):
    labels = cl.load_labels(make_dir(tmp_path))
    assert [r["grade"] for r in labels["sheets"]["venkatesh"]] == [2, 1, 0, 2, 2, 0, 1]
    cov = cl.coverage(labels)
    assert cov["fully_judged_needs"] == ["S1", "V1", "N1"]
    assert cov["partly_judged"] == {"venkatesh": [], "naman": []}


def test_blank_is_not_judged_not_zero(tmp_path):
    grades = {"venkatesh": {**FULL["venkatesh"], "R0006": None}, "naman": {**FULL["naman"], "R0002": "  "}}
    labels = cl.load_labels(make_dir(tmp_path, grades))
    v = {r["row_id"]: r["grade"] for r in labels["sheets"]["venkatesh"]}
    assert v["R0006"] is None and v["R0003"] == 0
    cov = cl.coverage(labels)
    assert cov["per_judge"]["venkatesh"]["V1"] == {"judged": 2, "total": 3}
    assert cov["partly_judged"] == {"venkatesh": ["V1"], "naman": ["S1"]}
    assert cov["fully_judged_needs"] == ["N1"]  # S1 needs both judges, V1 is partly judged


@pytest.mark.parametrize("value", [3, -1, "x", 1.5, True])
def test_bad_grade_is_an_error(tmp_path, value):
    grades = {"venkatesh": {**FULL["venkatesh"], "R0005": value}, "naman": FULL["naman"]}
    with pytest.raises(cl.LabelError, match="R0005"):
        cl.load_labels(make_dir(tmp_path, grades))


def test_grade_forms_accepted():
    assert [cl.parse_grade(v) for v in (0, 1, 2, "2", " 1 ", 2.0, None, "")] == [0, 1, 2, 2, 1, 2, None, None]


def test_reordered_rows_stop(tmp_path):
    make_dir(tmp_path)
    rows = cl.expected_rows(ROW_MAP, "venkatesh")
    rows[0], rows[1] = rows[1], rows[0]
    write_sheet(cl.sheet_path(tmp_path, "venkatesh"), "venkatesh", FULL["venkatesh"], rows)
    with pytest.raises(cl.LabelError, match="rows changed.*first difference at data row 1"):
        cl.load_labels(tmp_path)


def test_added_and_deleted_rows_stop(tmp_path):
    make_dir(tmp_path)
    rows = cl.expected_rows(ROW_MAP, "naman")
    write_sheet(cl.sheet_path(tmp_path, "naman"), "naman", FULL["naman"], rows[:-1])
    with pytest.raises(cl.LabelError, match=r"deleted \['R0009'\]"):
        cl.load_labels(tmp_path)
    write_sheet(cl.sheet_path(tmp_path, "naman"), "naman", FULL["naman"],
                rows + [{"row_id": "R0099", "need_id": "N1", "doc_id": "x"}])
    with pytest.raises(cl.LabelError, match=r"added \['R0099'\]"):
        cl.load_labels(tmp_path)


def test_column_order_change_stops(tmp_path):
    make_dir(tmp_path)
    header = list(COLUMNS)
    header[8], header[9] = header[9], header[8]
    write_sheet(cl.sheet_path(tmp_path, "naman"), "naman", FULL["naman"], header=header)
    with pytest.raises(cl.LabelError, match="column order changed"):
        cl.load_labels(tmp_path)


def test_kappa_known_example():
    # Confusion [[4,1,0],[1,2,0],[0,0,2]], n = 10, both margins (5, 3, 2).
    pairs = [(0, 0)] * 4 + [(0, 1), (1, 0)] + [(1, 1)] * 2 + [(2, 2)] * 2
    assert cl.confusion(pairs) == [[4, 1, 0], [1, 2, 0], [0, 0, 2]]
    # po = 0.8, pe = 0.38 -> 0.42 / 0.62
    assert cl.kappa(pairs) == pytest.approx(21 / 31)
    # linear: observed 0.1, expected 0.41 -> 1 - 10/41
    assert cl.kappa(pairs, "linear") == pytest.approx(31 / 41)
    # quadratic: observed 0.05, expected 0.305 -> 1 - 5/30.5
    assert cl.kappa(pairs, "quadratic") == pytest.approx(51 / 61)
    assert cl.kappa([(2, 2), (2, 2)]) is None  # one grade only: chance disagreement is zero


def test_agreement_and_disagreements(tmp_path):
    labels = cl.load_labels(make_dir(tmp_path))
    agree = cl.agreement(labels, cl.coverage(labels)["fully_judged_needs"])
    assert agree["needs"] == ["S1"]
    assert agree["overall"]["agreed"] == 2 and agree["overall"]["rows"] == 4
    assert [d["row_id"] for d in agree["disagreements"]] == ["R0002", "R0004"]
    assert agree["disagreements"][0]["notes"] == "venkatesh: unsure; naman: unsure"
    out = tmp_path / "out.csv"
    cl.write_disagreements(out, agree["disagreements"])
    text = out.read_text(encoding="utf-8-sig").splitlines()
    assert text[0] == "row_id,need,title,grade_venkatesh,grade_naman,notes"
    assert text[1].startswith("R0002,S1,Case d2,1,2,")


def test_no_kappa_until_both_finish(tmp_path):
    grades = {"venkatesh": FULL["venkatesh"], "naman": {**FULL["naman"], "R0004": None}}
    labels = cl.load_labels(make_dir(tmp_path, grades))
    agree = cl.agreement(labels, cl.coverage(labels)["fully_judged_needs"])
    assert agree["needs"] == [] and agree["overall"] is None and agree["disagreements"] == []


def test_adjudication_required_before_final_grades(tmp_path):
    labels = cl.load_labels(make_dir(tmp_path))
    with pytest.raises(cl.LabelError, match="2 shared disagreements have no adjudicated grade"):
        cl.final_grades(labels, {})
    partial = cl.read_adjudication(write_adjudication(tmp_path / "adj.csv", ["R0002,2,rule 2 met"]), labels)
    with pytest.raises(cl.LabelError, match=r"1 shared disagreements.*R0004"):
        cl.final_grades(labels, partial)
    adj = cl.read_adjudication(write_adjudication(tmp_path / "adj.csv", ["R0002,2,rule 2 met", "R0004,1,recited"]),
                               labels)
    final = cl.final_grades(labels, adj)
    assert final == {"R0001": 2, "R0002": 2, "R0003": 0, "R0004": 1,
                     "R0005": 2, "R0006": 0, "R0007": 1, "R0008": 1, "R0009": 0}


def test_adjudication_extra_columns_ignored(tmp_path):
    labels = cl.load_labels(make_dir(tmp_path))
    path = tmp_path / "adj.csv"
    path.write_text("row_id,need,grade_venkatesh,final_grade,note,reason\n"
                    "R0002,S1,1,2,x,rule 2 met\nR0004,S1,2,1,,recited\n", encoding="utf-8")
    assert cl.read_adjudication(path, labels) == {"R0002": 2, "R0004": 1}
    path.write_text("row_id,grade,reason\nR0002,2,x\n", encoding="utf-8")
    with pytest.raises(cl.LabelError, match="needs the columns"):
        cl.read_adjudication(path, labels)


@pytest.mark.parametrize("line,error", [
    ("R0001,2,x", "the judges agreed"),
    ("R0005,2,x", "not a shared row"),
    ("R0002,5,x", "not a grade"),
    ("R0002,2,", "reason is blank"),
])
def test_bad_adjudication_rows(tmp_path, line, error):
    labels = cl.load_labels(make_dir(tmp_path))
    with pytest.raises(cl.LabelError, match=error):
        cl.read_adjudication(write_adjudication(tmp_path / "adj.csv", [line]), labels)


def test_results_never_inside_repo():
    with pytest.raises(cl.LabelError, match="inside the repository"):
        cl.results_dir(BACKEND_DIR / "eval" / "results")


def test_cli_writes_report_and_csv(tmp_path, capsys):
    make_dir(tmp_path)
    out = tmp_path / "results"
    assert cl.main(["--in-dir", str(tmp_path), "--out-dir", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "SCORING BLOCKED" in printed
    assert (out / "disagreements_shared.csv").exists() and (out / "label_check_v2.json").exists()
