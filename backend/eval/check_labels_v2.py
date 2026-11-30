"""Check the returned corpus v2 judging sheets and build the final grades (gold_spec_v2.md section 6).

- Each sheet must keep its original shape: the builder's column order, and exactly the row_ids and need_ids
  that sheet_rows_v2.json assigns to that annotator, in the same order. Any added, deleted or reordered row
  stops the check (LabelError).
- relevance_A must be 0, 1 or 2. A blank cell means "not judged" (never 0); any other value is an error.
- Reports rows judged / total per need and per judge, and the needs that are only partly judged.
- Shared needs: once both judges have finished a need, Cohen's kappa (unweighted) and weighted kappa (linear
  and quadratic) are computed per need and over all finished shared needs, with the 3x3 confusion matrix.
  Disagreements go to results/disagreements_shared.csv for discussion.
- An adjudication CSV (row_id, final_grade, reason; other columns are ignored) settles disagreements. The final grade of a shared row is
  the agreed grade, or the adjudicated grade where the judges differed. final_grades() refuses while any
  shared disagreement has no adjudicated grade; the scorer calls it.

Reads ~/.cache/legal-research/gold_v2/ (judging_sheet_<annotator>.xlsx, sheet_rows_v2.json) and writes only to
its results/ folder (or --out-dir outside the repo). Never writes the sheets.

Usage (from the repository root):
    python backend/eval/check_labels_v2.py [--in-dir DIR] [--out-dir DIR] [--adjudication CSV]
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

EVAL_DIR = Path(__file__).resolve().parent
BACKEND_DIR = EVAL_DIR.parent
REPO_DIR = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from openpyxl import load_workbook  # noqa: E402

from eval.build_judging_sheet_v2 import ANNOTATORS, COLUMNS, DEFAULT_OUT_DIR, ROWS_NAME  # noqa: E402

DEFAULT_IN_DIR = DEFAULT_OUT_DIR
RESULTS_NAME = "results"
GRADES = (0, 1, 2)
DISAGREEMENTS_NAME = "disagreements_shared.csv"
REPORT_NAME = "label_check_v2.json"
DISAGREEMENT_FIELDS = ("row_id", "need", "title", "grade_venkatesh", "grade_naman", "notes")
ADJUDICATION_FIELDS = ("row_id", "final_grade", "reason")


class LabelError(Exception):
    """A sheet, row map or adjudication file that cannot be used as it is."""


def sheet_path(in_dir: Path, annotator: str) -> Path:
    return in_dir / f"judging_sheet_{annotator}.xlsx"


def load_row_map(in_dir: Path) -> dict[str, Any]:
    return json.loads((in_dir / ROWS_NAME).read_text(encoding="utf-8"))


def expected_rows(row_map: dict[str, Any], annotator: str) -> list[dict[str, str]]:
    """The rows the builder put in this annotator's sheet, in sheet order."""
    shared, owner = set(row_map["shared"]), row_map["owner"]
    return [r for r in row_map["rows"] if r["need_id"] in shared or owner.get(r["need_id"]) == annotator]


def parse_grade(value: Any) -> int | None:
    """0, 1 or 2; None for a blank cell. Raises ValueError for anything else."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        raise ValueError(f"not a grade: {value!r}")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    elif isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if isinstance(value, int) and value in GRADES:
        return value
    raise ValueError(f"not a grade: {value!r}")


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def read_sheet(path: Path, annotator: str, row_map: dict[str, Any]) -> list[dict[str, Any]]:
    """The rows of one returned sheet, checked against its original shape. Never writes the file."""
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        if "judging" not in wb.sheetnames:
            raise LabelError(f"{path.name}: no 'judging' tab")
        values = list(wb["judging"].iter_rows(values_only=True))
    finally:
        wb.close()
    if not values:
        raise LabelError(f"{path.name}: the 'judging' tab is empty")
    header = list(values[0])
    while header and header[-1] is None:
        header.pop()
    if tuple(header) != COLUMNS:
        raise LabelError(f"{path.name}: column order changed; expected {list(COLUMNS)}, found {header}")
    col = {c: i for i, c in enumerate(COLUMNS)}
    data = [r for r in values[1:] if any(v is not None and _text(v) for v in r)]
    got = [(_text(r[col["row_id"]]), _text(r[col["need_id"]])) for r in data]
    want = [(r["row_id"], r["need_id"]) for r in expected_rows(row_map, annotator)]
    if got != want:
        got_ids, want_ids = [g[0] for g in got], [w[0] for w in want]
        added = sorted(set(got_ids) - set(want_ids))
        deleted = sorted(set(want_ids) - set(got_ids))
        dup = sorted({i for i in got_ids if got_ids.count(i) > 1})
        first = next((i for i, (g, w) in enumerate(zip(got, want)) if g != w), min(len(got), len(want)))
        raise LabelError(
            f"{path.name}: rows changed (expected {len(want)}, found {len(got)}); added {added[:10]}, "
            f"deleted {deleted[:10]}, duplicated {dup[:10]}; first difference at data row {first + 1} "
            f"(expected {want[first] if first < len(want) else None}, found {got[first] if first < len(got) else None}). "
            "Restore the original row order and rows.")
    rows, bad = [], []
    for r in data:
        row_id = _text(r[col["row_id"]])
        try:
            grade = parse_grade(r[col["relevance_A"]])
        except ValueError as exc:
            bad.append(f"{row_id}: {exc}")
            continue
        rows.append({"row_id": row_id, "need_id": _text(r[col["need_id"]]), "title": _text(r[col["title"]]),
                     "grade": grade, "notes": _text(r[col["notes_A"]])})
    if bad:
        raise LabelError(f"{path.name}: {len(bad)} relevance_A cells are not 0, 1, 2 or blank: {bad[:20]}")
    return rows


def load_labels(in_dir: Path) -> dict[str, Any]:
    """The row map and both checked sheets."""
    row_map = load_row_map(in_dir)
    return {"row_map": row_map,
            "sheets": {a: read_sheet(sheet_path(in_dir, a), a, row_map) for a in ANNOTATORS}}


def coverage(labels: dict[str, Any]) -> dict[str, Any]:
    """Rows judged / total per need and per judge, the partly judged needs, and the finished needs."""
    row_map = labels["row_map"]
    per_judge: dict[str, dict[str, dict[str, int]]] = {}
    for annotator, rows in labels["sheets"].items():
        counts: dict[str, dict[str, int]] = {}
        for r in rows:
            c = counts.setdefault(r["need_id"], {"judged": 0, "total": 0})
            c["total"] += 1
            c["judged"] += r["grade"] is not None
        per_judge[annotator] = counts
    partly = {a: [n for n, c in counts.items() if 0 < c["judged"] < c["total"]] for a, counts in per_judge.items()}
    finished_by = {a: {n for n, c in counts.items() if c["judged"] == c["total"]} for a, counts in per_judge.items()}
    need_order = list(dict.fromkeys(r["need_id"] for r in row_map["rows"]))
    finished = []
    for need in need_order:
        judges = list(ANNOTATORS) if need in row_map["shared"] else [row_map["owner"][need]]
        if all(need in finished_by[a] for a in judges):
            finished.append(need)
    return {"per_judge": per_judge, "partly_judged": partly, "fully_judged_needs": finished}


def kappa(pairs: list[tuple[int, int]], weighting: str = "none") -> float | None:
    """Cohen's kappa over grades 0/1/2 with disagreement weights none (unweighted), linear or quadratic.
    None when chance disagreement is zero (both judges used one and the same grade only)."""
    k = len(GRADES)
    if weighting == "none":
        w = [[0.0 if i == j else 1.0 for j in range(k)] for i in range(k)]
    elif weighting == "linear":
        w = [[abs(i - j) / (k - 1) for j in range(k)] for i in range(k)]
    elif weighting == "quadratic":
        w = [[(i - j) ** 2 / (k - 1) ** 2 for j in range(k)] for i in range(k)]
    else:
        raise ValueError(f"unknown weighting {weighting!r}")
    n = len(pairs)
    if n == 0:
        return None
    m = confusion(pairs)
    rows = [sum(m[i]) for i in range(k)]
    cols = [sum(m[i][j] for i in range(k)) for j in range(k)]
    observed = sum(w[i][j] * m[i][j] for i in range(k) for j in range(k)) / n
    expected = sum(w[i][j] * rows[i] * cols[j] for i in range(k) for j in range(k)) / (n * n)
    if expected == 0:
        return None
    return 1.0 - observed / expected


def confusion(pairs: list[tuple[int, int]]) -> list[list[int]]:
    """3x3 counts: rows = first judge's grade, columns = second judge's grade."""
    m = [[0] * len(GRADES) for _ in GRADES]
    for a, b in pairs:
        m[a][b] += 1
    return m


def _agreement_block(pairs: list[tuple[int, int]]) -> dict[str, Any]:
    return {"rows": len(pairs), "agreed": sum(a == b for a, b in pairs),
            "kappa": kappa(pairs), "kappa_linear": kappa(pairs, "linear"),
            "kappa_quadratic": kappa(pairs, "quadratic"),
            "confusion": confusion(pairs), "confusion_axes": f"rows {ANNOTATORS[0]}, columns {ANNOTATORS[1]}, grades 0/1/2"}


def shared_pairs(labels: dict[str, Any]) -> list[dict[str, Any]]:
    """One record per shared row with both judges' grades (None when not judged)."""
    shared = set(labels["row_map"]["shared"])
    a, b = ANNOTATORS
    by_b = {r["row_id"]: r for r in labels["sheets"][b] if r["need_id"] in shared}
    out = []
    for r in labels["sheets"][a]:
        if r["need_id"] in shared:
            other = by_b[r["row_id"]]
            notes = "; ".join(f"{who}: {n}" for who, n in ((a, r["notes"]), (b, other["notes"])) if n)
            out.append({"row_id": r["row_id"], "need": r["need_id"], "title": r["title"],
                        f"grade_{a}": r["grade"], f"grade_{b}": other["grade"], "notes": notes})
    return out


def agreement(labels: dict[str, Any], finished: list[str]) -> dict[str, Any]:
    """Kappa per finished shared need and over all finished shared needs, and the disagreements."""
    a, b = ANNOTATORS
    records = [p for p in shared_pairs(labels) if p["need"] in finished]
    per_need = {}
    for need in [n for n in labels["row_map"]["shared"] if n in finished]:
        per_need[need] = _agreement_block([(p[f"grade_{a}"], p[f"grade_{b}"]) for p in records if p["need"] == need])
    overall = _agreement_block([(p[f"grade_{a}"], p[f"grade_{b}"]) for p in records]) if records else None
    disagreements = [p for p in records if p[f"grade_{a}"] != p[f"grade_{b}"]]
    return {"needs": list(per_need), "per_need": per_need, "overall": overall, "disagreements": disagreements}


def read_adjudication(path: Path, labels: dict[str, Any]) -> dict[str, int]:
    """row_id -> final grade, only for shared rows where both judges graded and differed."""
    a, b = ANNOTATORS
    pairs = {p["row_id"]: p for p in shared_pairs(labels)}
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        found = [h.strip() for h in reader.fieldnames or []]
        if any(found.count(c) != 1 for c in ADJUDICATION_FIELDS):
            raise LabelError(f"{path.name}: needs the columns {list(ADJUDICATION_FIELDS)} once each "
                             f"(other columns are ignored), found {reader.fieldnames}")
        reader.fieldnames = found
        out, problems = {}, []
        for line, rec in enumerate(reader, start=2):
            row_id = _text(rec["row_id"])
            p = pairs.get(row_id)
            try:
                grade = parse_grade(rec["final_grade"])
            except ValueError as exc:
                problems.append(f"line {line} {row_id}: {exc}")
                continue
            if p is None:
                problems.append(f"line {line}: {row_id!r} is not a shared row")
            elif row_id in out:
                problems.append(f"line {line}: {row_id} adjudicated twice")
            elif grade is None:
                problems.append(f"line {line} {row_id}: final_grade is blank")
            elif not _text(rec["reason"]):
                problems.append(f"line {line} {row_id}: reason is blank")
            elif p[f"grade_{a}"] is None or p[f"grade_{b}"] is None:
                problems.append(f"line {line} {row_id}: not yet judged by both judges")
            elif p[f"grade_{a}"] == p[f"grade_{b}"]:
                problems.append(f"line {line} {row_id}: the judges agreed ({p[f'grade_{a}']}); nothing to adjudicate")
            else:
                out[row_id] = grade
    if problems:
        raise LabelError(f"{path.name}: {len(problems)} problems: {problems[:20]}")
    return out


def final_grades(labels: dict[str, Any], adjudicated: dict[str, int]) -> dict[str, int]:
    """row_id -> final grade for every row with one. Own needs: the owner's grade. Shared rows: the agreed
    grade, or the adjudicated grade where the judges differed. Refuses while any shared disagreement is
    unadjudicated."""
    a, b = ANNOTATORS
    owner = labels["row_map"]["owner"]
    shared = set(labels["row_map"]["shared"])
    final: dict[str, int] = {}
    for annotator, rows in labels["sheets"].items():
        for r in rows:
            if r["need_id"] not in shared and owner[r["need_id"]] == annotator and r["grade"] is not None:
                final[r["row_id"]] = r["grade"]
    missing = []
    for p in shared_pairs(labels):
        ga, gb = p[f"grade_{a}"], p[f"grade_{b}"]
        if ga is None or gb is None:
            continue
        if ga == gb:
            final[p["row_id"]] = ga
        elif p["row_id"] in adjudicated:
            final[p["row_id"]] = adjudicated[p["row_id"]]
        else:
            missing.append(p["row_id"])
    if missing:
        raise LabelError(f"{len(missing)} shared disagreements have no adjudicated grade: {missing[:20]}; "
                         "settle them and pass --adjudication")
    return final


def results_dir(out_dir: Path) -> Path:
    out_dir = out_dir.expanduser().resolve()
    if out_dir.is_relative_to(REPO_DIR.resolve()):
        raise LabelError(f"refusing to write results inside the repository: {out_dir}")
    return out_dir


def write_disagreements(path: Path, disagreements: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=DISAGREEMENT_FIELDS)
        writer.writeheader()
        for d in disagreements:
            writer.writerow({k: d[k] for k in DISAGREEMENT_FIELDS})


def check(in_dir: Path, adjudication: Path | None = None) -> dict[str, Any]:
    labels = load_labels(in_dir)
    cov = coverage(labels)
    agree = agreement(labels, cov["fully_judged_needs"])
    adjudicated = read_adjudication(adjudication, labels) if adjudication else {}
    a, b = ANNOTATORS
    unsettled = [d["row_id"] for d in agree["disagreements"] if d["row_id"] not in adjudicated]
    return {"labels": labels, "coverage": cov, "agreement": agree, "adjudicated": adjudicated,
            "unsettled": unsettled,
            "shared_not_finished": [n for n in labels["row_map"]["shared"] if n not in cov["fully_judged_needs"]]}


def _fmt(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.3f}"


def report_lines(result: dict[str, Any]) -> list[str]:
    cov, agree, row_map = result["coverage"], result["agreement"], result["labels"]["row_map"]
    lines = ["Sheets: row_ids, row count and column order match sheet_rows_v2.json; every filled relevance_A is 0/1/2."]
    for annotator, counts in cov["per_judge"].items():
        lines.append(f"\n{annotator}: {sum(c['judged'] for c in counts.values())}/"
                     f"{sum(c['total'] for c in counts.values())} rows judged")
        for need, c in counts.items():
            tag = "shared" if need in row_map["shared"] else "own"
            state = "done" if c["judged"] == c["total"] else ("PARTLY JUDGED" if c["judged"] else "not started")
            lines.append(f"  {need:5} {tag:6} {c['judged']:3}/{c['total']:<3} {state}")
    lines.append("")
    for annotator, needs in cov["partly_judged"].items():
        lines.append(f"partly judged ({annotator}): {needs or 'none'}")
    lines.append(f"fully judged needs: {cov['fully_judged_needs']}")
    if result["shared_not_finished"]:
        lines.append(f"shared needs not yet finished by both judges (no kappa for them): {result['shared_not_finished']}")
    for need, blk in agree["per_need"].items():
        lines.append(f"\n{need}: {blk['agreed']}/{blk['rows']} agreed; kappa {_fmt(blk['kappa'])}, "
                     f"linear {_fmt(blk['kappa_linear'])}, quadratic {_fmt(blk['kappa_quadratic'])}")
        lines.append(f"  confusion ({blk['confusion_axes']}): {blk['confusion']}")
    if agree["overall"]:
        o = agree["overall"]
        lines.append(f"\nshared overall ({', '.join(agree['needs'])}): {o['agreed']}/{o['rows']} agreed; kappa "
                     f"{_fmt(o['kappa'])}, linear {_fmt(o['kappa_linear'])}, quadratic {_fmt(o['kappa_quadratic'])}")
        lines.append(f"  confusion ({o['confusion_axes']}): {o['confusion']}")
        lines.append(f"disagreements: {len(agree['disagreements'])}; adjudicated: {len(result['adjudicated'])}; "
                     f"unsettled: {len(result['unsettled'])}")
    if result["unsettled"]:
        lines.append("SCORING BLOCKED until every shared disagreement has an adjudicated grade.")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--in-dir", type=Path, default=DEFAULT_IN_DIR)
    parser.add_argument("--out-dir", type=Path, help="default: <in-dir>/results")
    parser.add_argument("--adjudication", type=Path, help="CSV with row_id, final_grade, reason")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    in_dir = args.in_dir.expanduser()
    try:
        out_dir = results_dir(args.out_dir or in_dir / RESULTS_NAME)
        result = check(in_dir, args.adjudication)
    except (LabelError, FileNotFoundError) as exc:
        print(f"STOP: {exc}", file=sys.stderr)
        return 1
    for line in report_lines(result):
        print(line)
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {k: result[k] for k in ("coverage", "agreement", "unsettled", "shared_not_finished")}
    report["adjudicated_rows"] = sorted(result["adjudicated"])
    (out_dir / REPORT_NAME).write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    written = [out_dir / REPORT_NAME]
    if result["agreement"]["needs"]:
        write_disagreements(out_dir / DISAGREEMENTS_NAME, result["agreement"]["disagreements"])
        written.append(out_dir / DISAGREEMENTS_NAME)
    print("\nwrote " + ", ".join(str(p) for p in written))
    return 0


if __name__ == "__main__":
    sys.exit(main())
