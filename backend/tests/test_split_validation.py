"""corpus/split_validation.py: pre-registered split-only validation sheet (synthetic data)."""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from corpus import split_validation as sv  # noqa: E402
from corpus import validation  # noqa: E402

JUDGE_BODY = "Prashant Kumar Mishra, J.\nLeave granted.\n2. This appeal by special leave is directed against. " * 5
NO_JUDGE_BODY = "1. Leave granted.\n2. This appeal by special leave is directed against the judgment. " * 5


def write_record(work: Path, doc_id: str, split_method: str, body: str, error: str | None = None) -> None:
    path = work / "text" / f"{doc_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"doc_id": doc_id, "error": error, "split_method": split_method,
                                "headnote": "H", "proceedings": "P", "body": body}), encoding="utf-8")


def work_dir(tmp_path: Path, judge: int = 40, no_judge: int = 14) -> tuple[Path, Path]:
    work = tmp_path / "work"
    ids = []
    for i in range(judge):
        ids.append((f"2025_1_{i}_{i}", sv.SPLIT_METHOD, JUDGE_BODY))
    for i in range(no_judge):
        ids.append((f"2024_2_{i}_{i}", sv.SPLIT_METHOD, NO_JUDGE_BODY))
    ids += [("2024_9_1_1", "jurisdiction", JUDGE_BODY),           # not changed by the rule
            ("2008_1_1_1", "jurisdiction+delivered", JUDGE_BODY),
            ("2025_9_dev", sv.SPLIT_METHOD, JUDGE_BODY),            # dev document
            ("2025_9_sample", sv.SPLIT_METHOD, JUDGE_BODY),         # one of the 55
            ("2025_9_cal", sv.SPLIT_METHOD, NO_JUDGE_BODY),         # calibration
            ("2025_9_failed", sv.SPLIT_METHOD, JUDGE_BODY)]         # failed PDF in the manifest
    for doc_id, method, body in ids:
        write_record(work, doc_id, method, body)
    write_record(work, "2025_9_error", sv.SPLIT_METHOD, JUDGE_BODY, error="data loss")
    all_ids = [d for d, _, _ in ids] + ["2025_9_error", "2025_9_no_text"]
    (work / "candidates.jsonl").write_text("\n".join(json.dumps(
        {"doc_id": d, "year": int(d[:4]), "title": f"T {d}", "citation": "C", "pdf_url": f"https://x.test/{d}.pdf"})
        for d in all_ids), encoding="utf-8")
    (work / "pdf_manifest.jsonl").write_text(json.dumps({"doc_id": "2025_9_failed", "status": "failed"}) + "\n",
                                             encoding="utf-8")
    (work / "validation").mkdir()
    (work / "validation" / "validation_key.json").write_text(json.dumps(
        {"seed": 1, "sample": [{"doc_id": "2025_9_sample", "stratum": "weak_split"}],
         "calibration": [{"doc_id": "2025_9_cal", "stratum": "weak_split"}]}), encoding="utf-8")
    (work / "validation" / validation.HUMAN_REST_SHEET).write_text("item,doc_id\n", encoding="utf-8")
    dev = tmp_path / "dev.json"
    dev.write_text(json.dumps({"documents": [{"doc_id": "2025_9_dev"}]}), encoding="utf-8")
    return work, dev


def test_pre_registered_constants() -> None:
    assert sv.SEED == 20261131 == validation.DEFAULT_SEED + 4
    assert sv.STRATA == ("judge_line", "no_judge_line") and sv.QUOTAS == {"judge_line": 30, "no_judge_line": 10}
    assert sv.ACCEPTANCE == {"weighted_split_accuracy": 0.90}
    assert sv.SHEET_COLUMNS == ("item", "doc_id", "title", "pdf_url", "body_starts_with", "split_correct", "notes")
    assert sv.SPLIT_METHOD == "jurisdiction+digital_heading"


@pytest.mark.parametrize("body, stratum", [
    ("Prashant Kumar Mishra, J.\nLeave granted.", "judge_line"),
    ("\n  Sanjiv Khanna, CJI.\nThis appeal", "judge_line"),
    ("B.V. NAGARATHNA, J. :\n1. Leave", "judge_line"),
    ("1. Leave granted.\n2. The appeal", "no_judge_line"),
    ("Leave granted.", "no_judge_line"),
    ("Heard learned counsel for the parties and J.", "no_judge_line"),  # J. inside a long sentence
    ("", "no_judge_line"),
])
def test_stratum_from_first_body_line(body: str, stratum: str) -> None:
    assert sv.stratum({"body": body}) == stratum


def test_population_counts_only_and_exclusions(tmp_path: Path) -> None:
    work, dev = work_dir(tmp_path)
    pop = sv.split_population(work, dev_path=dev)
    assert pop["population"] == {"judge_line": 40, "no_judge_line": 14}
    assert pop["excluded"] == {"dev_documents": 1, "validation_sample": 1, "calibration": 1,
                               "failed_or_unextracted": 3}
    assert set(pop) == {"population", "excluded", "split_method", "seed"}  # no ids, no text
    printed: list[str] = []
    assert sv.main(["--work-dir", str(work), "population", "--dev-docs", str(dev)], out=printed.append) == 0
    assert json.loads(printed[0]) == pop


def test_sheet_minimal_seeded_blind_and_recorded(tmp_path: Path) -> None:
    work, dev = work_dir(tmp_path)
    key_before = (work / "validation" / "validation_key.json").read_bytes()
    rest_before = (work / "validation" / validation.HUMAN_REST_SHEET).read_bytes()
    printed: list[str] = []
    key = sv.make_split_sheet(work, dev_path=dev, out=printed.append)
    sheet = work / sv.OUT_DIR / sv.SHEET_NAME
    assert printed == [f"Wrote {sheet}: 40 documents (judge_line 30, no_judge_line 10)"]

    with sheet.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        header, rows = tuple(reader.fieldnames or []), list(reader)
    assert header == sv.SHEET_COLUMNS and len(rows) == 40
    assert all(r["split_correct"] == "" and r["notes"] == "" for r in rows)
    assert [r["item"] for r in rows] == [str(i) for i in range(1, 41)]
    excluded = {"2025_9_dev", "2025_9_sample", "2025_9_cal", "2025_9_failed", "2025_9_error", "2024_9_1_1"}
    assert not {r["doc_id"] for r in rows} & excluded
    by_id = {r["doc_id"]: r for r in rows}
    assert all(r["title"] == f"T {d}" and r["pdf_url"].endswith(f"{d}.pdf") for d, r in by_id.items())
    assert all(r["body_starts_with"] == validation._body_start({"body": JUDGE_BODY if d.startswith("2025")
                                                                  else NO_JUDGE_BODY}) for d, r in by_id.items())
    strata = [("judge_line" if d.startswith("2025") else "no_judge_line") for d in by_id]
    assert strata.count("judge_line") == 30 and strata.count("no_judge_line") == 10
    assert strata != sorted(strata) and strata != sorted(strata, reverse=True)  # order does not group strata

    saved = json.loads((work / sv.OUT_DIR / sv.KEY_NAME).read_text(encoding="utf-8"))
    assert saved == key and saved["seed"] == sv.SEED and saved["quotas"] == sv.QUOTAS
    assert saved["population"] == {"judge_line": 40, "no_judge_line": 14} and saved["short_strata"] == []
    assert {i["doc_id"]: i["stratum"] for i in saved["sample"]} == dict(zip(by_id, strata))
    assert saved["sheet_sha256"] == hashlib.sha256(sheet.read_bytes()).hexdigest()
    assert saved["text_sha256"] == {d: hashlib.sha256((work / "text" / f"{d}.json").read_bytes()).hexdigest()
                                    for d in sorted(by_id)}
    assert saved["rule"]["split_method"] == sv.SPLIT_METHOD and "Supreme" in saved["rule"]["pattern"]
    assert saved["acceptance"] == sv.ACCEPTANCE
    # validation_key.json and the 30-document sheet are not touched.
    assert (work / "validation" / "validation_key.json").read_bytes() == key_before
    assert (work / "validation" / validation.HUMAN_REST_SHEET).read_bytes() == rest_before

    # Seeded: the same inputs elsewhere give the same sheet; never overwritten.
    work2, dev2 = work_dir(tmp_path / "again")
    sv.make_split_sheet(work2, dev_path=dev2, out=lambda _: None)
    assert (work2 / sv.OUT_DIR / sv.SHEET_NAME).read_bytes() == sheet.read_bytes()
    with pytest.raises(ValueError, match="refusing to overwrite"):
        sv.make_split_sheet(work, dev_path=dev, out=lambda _: None)


def test_short_stratum_takes_all_and_is_recorded(tmp_path: Path) -> None:
    work, dev = work_dir(tmp_path, judge=35, no_judge=4)
    key = sv.make_split_sheet(work, dev_path=dev, out=lambda _: None)
    assert key["short_strata"] == ["no_judge_line"]
    assert sum(i["stratum"] == "no_judge_line" for i in key["sample"]) == 4 and len(key["sample"]) == 34


def test_report_template_states_the_non_legal_annotator_and_design() -> None:
    from string import Template

    text = sv.TEMPLATE_PATH.read_text(encoding="utf-8")
    assert "non-legal annotator" in text and "not by the legally trained annotator" in text
    assert "item, doc_id, title,\npdf_url, body_starts_with, split_correct, notes" in text
    assert "≥ 0.90" in text and "base seed + 4" in text and "before any labelling" in text
    names = {m.group("named") or m.group("braced") for m in Template.pattern.finditer(text)
             if m.group("named") or m.group("braced")}
    assert {"seed", "population", "quotas", "excluded", "verdict", "weighted", "diff_check"} <= names


# --- score (synthetic keys and sheets in tmp_path only) ----------------------

POP = {"judge_line": 129, "no_judge_line": 19}
JUDGE_IDS = [f"S_2025_1_{i}_{i}" for i in range(30)]  # mixed case: doc_id case must be kept
NO_JUDGE_IDS = [f"2024_2_{i}_{i}" for i in range(10)]
ALL_IDS = JUDGE_IDS + NO_JUDGE_IDS


def blank_sheet() -> bytes:
    rows = ["item,doc_id,title,pdf_url,body_starts_with,split_correct,notes"]
    rows += [f"{n},{d},T {d},https://x.test/{d}.pdf,Body,," for n, d in enumerate(ALL_IDS, 1)]
    return ("\r\n".join(rows) + "\r\n").encode("utf-8")


def split_setup(tmp_path: Path, labels: dict[str, str] | None = None, notes: dict[str, str] | None = None,
                rows: list[tuple[str, str, str]] | None = None, encoding: str = "utf-8") -> tuple[Path, Path]:
    """(work_dir, labelled csv). ``labels`` overrides the all-yes default; ``rows`` replaces the rows entirely."""
    work = tmp_path / "work"
    target = work / sv.OUT_DIR
    target.mkdir(parents=True)
    sheet = blank_sheet()
    (target / sv.SHEET_NAME).write_bytes(sheet)
    key = {"seed": sv.SEED, "quotas": sv.QUOTAS, "population": POP, "short_strata": [],
           "excluded": {"dev_documents": 4, "validation_sample": 2, "calibration": 0, "failed_or_unextracted": 1},
           "acceptance": sv.ACCEPTANCE, "bootstrap_resamples": sv.BOOTSTRAP_RESAMPLES,
           "sample": [{"doc_id": d, "stratum": "judge_line"} for d in JUDGE_IDS]
                     + [{"doc_id": d, "stratum": "no_judge_line"} for d in NO_JUDGE_IDS],
           "sheet_sha256": hashlib.sha256(sheet).hexdigest()}
    (target / sv.KEY_NAME).write_text(json.dumps(key, indent=1) + "\n", encoding="utf-8")
    if rows is None:
        values = {d: "yes" for d in ALL_IDS} | (labels or {})
        rows = [(d, v, (notes or {}).get(d, "")) for d, v in values.items()]
    labelled = tmp_path / "labelled.csv"
    with labelled.open("w", newline="", encoding=encoding) as f:
        w = csv.writer(f)
        w.writerow(list(sv.SHEET_COLUMNS))
        for n, (d, v, note) in enumerate(rows, 1):
            w.writerow([n, d, f"T {d}", "u", "Body", v, note])
    return work, labelled


def run_score(work: Path, labelled: Path, out: Path) -> tuple[dict, list[str]]:
    printed: list[str] = []
    return sv.score_split(work, labelled, out, out=printed.append), printed


def test_score_all_yes_is_one_and_accepted(tmp_path: Path) -> None:
    work, labelled = split_setup(tmp_path)
    out = tmp_path / "report.md"
    result, printed = run_score(work, labelled, out)
    assert result["weighted"] == 1.0 and result["accepted"] and result["verdict"] == "ACCEPTED"
    assert result["weighted_ci"] == [1.0, 1.0] and result["na"] == 0 and result["no_ids"] == []
    assert result["per_stratum"]["judge_line"] == {"N": 129, "judged": 30, "correct": 30, "accuracy": 1.0,
                                                   "ci": validation.wilson(30, 30)}
    assert result["labels_sha256"] == hashlib.sha256(labelled.read_bytes()).hexdigest()
    text = "\n".join(printed)
    assert printed[0] == "ACCEPTED" and result["labels_sha256"] in text and "[1.0, 1.0]" in text
    report = out.read_text(encoding="utf-8")
    assert "**ACCEPTED**" in report and "Marked `no`: none" in report and "Notes: none" in report
    assert "$" not in report  # every placeholder filled


def test_score_just_below_threshold_is_not_accepted(tmp_path: Path) -> None:
    # judge_line 26/30, no_judge_line 10/10: unweighted 36/40 = 0.90 would pass; weighted 0.8838 does not.
    misses = {d: "no" for d in JUDGE_IDS[:4]}
    work, labelled = split_setup(tmp_path, labels=misses, notes={JUDGE_IDS[0]: "starts in counsel list"})
    out = tmp_path / "report.md"
    result, printed = run_score(work, labelled, out)
    assert result["weighted"] == round((129 * 26 / 30 + 19 * 1.0) / 148, 4) == 0.8838
    assert not result["accepted"] and result["verdict"].startswith("NOT ACCEPTED")
    assert result["no_ids"] == sorted(JUDGE_IDS[:4])
    assert result["per_stratum"]["judge_line"]["ci"] == validation.wilson(26, 30)
    lo, hi = result["weighted_ci"]
    assert lo <= result["weighted"] <= hi
    report = out.read_text(encoding="utf-8")
    assert "NOT ACCEPTED" in report and all(d in report for d in JUDGE_IDS[:4])
    assert f"{JUDGE_IDS[0]}: starts in counsel list" in report
    assert printed[0].startswith("NOT ACCEPTED")


def test_score_na_excluded_from_judged_and_reported(tmp_path: Path) -> None:
    work, labelled = split_setup(tmp_path, labels={JUDGE_IDS[5]: " NA "})
    out = tmp_path / "report.md"
    result, printed = run_score(work, labelled, out)
    assert result["na"] == 1 and result["per_stratum"]["judge_line"]["judged"] == 29
    assert result["weighted"] == 1.0
    assert any("na: 1" in line for line in printed) and "`na`: 1" in out.read_text(encoding="utf-8")


def test_score_same_seed_same_bootstrap_interval(tmp_path: Path) -> None:
    work, labelled = split_setup(tmp_path, labels={JUDGE_IDS[0]: "no", NO_JUDGE_IDS[0]: "no"})
    first, _ = run_score(work, labelled, tmp_path / "a.md")
    second, _ = run_score(work, labelled, tmp_path / "b.md")
    assert first["weighted_ci"] == second["weighted_ci"] and first["weighted_ci"][0] < first["weighted_ci"][1]


def test_score_sheet_hash_mismatch(tmp_path: Path) -> None:
    work, labelled = split_setup(tmp_path)
    sheet = work / sv.OUT_DIR / sv.SHEET_NAME
    sheet.write_bytes(sheet.read_bytes() + b"\r\n")
    with pytest.raises(ValueError, match="SHA-256"):
        run_score(work, labelled, tmp_path / "report.md")
    assert not (tmp_path / "report.md").exists()


@pytest.mark.parametrize("change, match", [
    (lambda rows: rows[:-1], "missing"),                              # 39 ids
    (lambda rows: rows + [("2099_1_1_1", "yes", "")], "unexpected"),  # 41 ids
    (lambda rows: [(d.lower(), v, n) for d, v, n in rows], "missing"),  # case is kept, not folded
])
def test_score_id_mismatch(tmp_path: Path, change, match: str) -> None:
    work, labelled = split_setup(tmp_path, rows=change([(d, "yes", "") for d in ALL_IDS]))
    with pytest.raises(ValueError, match=match):
        run_score(work, labelled, tmp_path / "report.md")
    assert not (tmp_path / "report.md").exists()


def test_score_duplicate_id(tmp_path: Path) -> None:
    rows = [(d, "yes", "") for d in ALL_IDS]
    work, labelled = split_setup(tmp_path, rows=rows[:-1] + [(" " + JUDGE_IDS[0] + " ", "yes", "")])
    with pytest.raises(ValueError, match=f"duplicate.*{JUDGE_IDS[0]}"):
        run_score(work, labelled, tmp_path / "report.md")


@pytest.mark.parametrize("value", ["maybe", "", "y"])
def test_score_bad_value(tmp_path: Path, value: str) -> None:
    work, labelled = split_setup(tmp_path, labels={NO_JUDGE_IDS[3]: value})
    with pytest.raises(ValueError, match="row 34.*split_correct must be yes, no or na"):
        run_score(work, labelled, tmp_path / "report.md")


def test_score_bom_and_spaces_on_doc_id(tmp_path: Path) -> None:
    work, labelled = split_setup(tmp_path, rows=[(f"  {d} ", " Yes ", "") for d in ALL_IDS], encoding="utf-8-sig")
    assert labelled.read_bytes().startswith(b"\xef\xbb\xbf")
    result, _ = run_score(work, labelled, tmp_path / "report.md")
    assert result["weighted"] == 1.0 and result["per_stratum"]["no_judge_line"]["judged"] == 10


def test_score_refuses_out_inside_repo(tmp_path: Path) -> None:
    work, labelled = split_setup(tmp_path)
    inside = sv.REPO_ROOT / "backend" / "split_report_must_not_exist.md"
    assert not inside.exists()
    with pytest.raises(ValueError, match="inside the repository"):
        run_score(work, labelled, inside)
    assert not inside.exists()


def test_score_refuses_existing_report(tmp_path: Path) -> None:
    work, labelled = split_setup(tmp_path)
    out = tmp_path / "report.md"
    out.write_text("earlier report\n", encoding="utf-8")
    with pytest.raises(ValueError, match="refusing to overwrite"):
        run_score(work, labelled, out)
    assert out.read_text(encoding="utf-8") == "earlier report\n"


def test_score_does_not_modify_inputs_and_writes_scored_at(tmp_path: Path) -> None:
    import re

    work, labelled = split_setup(tmp_path, labels={JUDGE_IDS[1]: "no"})
    paths = [labelled, work / sv.OUT_DIR / sv.SHEET_NAME, work / sv.OUT_DIR / sv.KEY_NAME]
    before = [p.read_bytes() for p in paths]
    out = tmp_path / "report.md"
    result, _ = run_score(work, labelled, out)
    assert [p.read_bytes() for p in paths] == before
    assert sorted(p.name for p in (work / sv.OUT_DIR).iterdir()) == sorted([sv.KEY_NAME, sv.SHEET_NAME])
    report = out.read_text(encoding="utf-8")
    assert re.search(r"Scored at \d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00 \(UTC\)", report)
    assert f"Scored at {result['scored_at']} (UTC)" in report
    assert f"Labelled sheet SHA-256: `{result['labels_sha256']}`" in report
    assert report.count("NOT RECORDED") == 6


def test_score_cli(tmp_path: Path) -> None:
    work, labelled = split_setup(tmp_path)
    out = tmp_path / "report.md"
    printed: list[str] = []
    assert sv.main(["--work-dir", str(work), "score", "--labels", str(labelled), "--out", str(out)],
                   out=printed.append) == 0
    assert out.is_file() and printed[0] == "ACCEPTED"
