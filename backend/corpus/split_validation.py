"""Split-only validation of the Digital SCR headnote/body rule (jurisdiction+digital_heading).

PRE-REGISTERED DESIGN (committed with this generator, before any labelling)
---------------------------------------------------------------------------
Why: the frozen split rule failed on 4 of 5 weak_split documents in the 25
human-labelled validation documents, all 2024-25 Digital SCR judgments split
by the jurisdiction line alone. Those 4 are development documents
(corpus/dev_docs.json). The rule was changed (pdf_pipeline.DIGITAL_HEADING,
split_method ``jurisdiction+digital_heading``) and is validated here, on
fresh documents, for the split only. The inclusion rule is not touched: its
inputs are unchanged on every document the new rule affects.

Population: extracted candidates whose re-extracted record has
split_method ``jurisdiction+digital_heading``, excluding
  - development documents (corpus/dev_docs.json),
  - the 55 validation documents and the 5 calibration documents
    (validation/validation_key.json, read only),
  - failed, missing or extraction_failed PDFs and records with an
    extraction error.

Strata, by the first non-empty line of the new body:
  judge_line     it ends with ", J." or ", CJI." (optionally ":"), i.e. the
                 authoring judge's name line, e.g. "Abhay S. Oka, J."
  no_judge_line  anything else (e.g. "1. Leave granted."): the riskier shape,
                 oversampled
Quotas: judge_line 30, no_judge_line 10 (a stratum with fewer documents is
taken whole and recorded as short). Seed 20261131 (the validation base seed
20261127 + 4; +1 calibration, +2 human subset, +3 the other-30 sheet). One
random.Random(seed): each stratum's members are sorted by doc_id, shuffled
and the first quota taken, in stratum order; the combined rows are then
shuffled for the sheet, so the order does not reveal the strata.

Annotation: one non-legal annotator (the project author) fills in only
``split_correct`` (and optional ``notes``) on a minimal sheet:
item, doc_id, title, pdf_url, body_starts_with, split_correct, notes.
``body_starts_with`` is the first 150 characters of the new body.
Rule for the annotator, from the PDF: ``yes`` if body_starts_with begins
where the judgment itself begins: the authoring judge's name line, or, when
no judge is named before it, the first line of the judgment text (e.g.
"1. Leave granted."); ``no`` if it begins inside the headnote, the case
details or the counsel list, or later than the start of the judgment;
``na`` only if the PDF has no headnote. No legal judgment is needed; the
5-document weak_split calibration is replaced by the 4 development
documents, inspected jointly as worked examples and not scored.

Statistic and acceptance: per-stratum share of judged (yes/no) documents
that are ``yes``, with 95% Wilson intervals; pooled accuracy weighted by
stratum population (sum N_s * acc_s / sum N_s) with a 95% stratified
percentile bootstrap (10,000 resamples, seed 20261131). The rule is ACCEPTED
if the weighted pooled accuracy is >= 0.90 (point estimate, as in the main
protocol); otherwise NOT ACCEPTED: these documents become development
documents and any further change is validated on a fresh draw.

Reporting (corpus/split_validation_report_template.md): the rule change,
counts by split_method and year, the extraction diff check (every other
record unchanged apart from extraction timestamps), the inclusion-unchanged
check, the residual known-weak splits (2024-26 documents still
``jurisdiction`` and the pre-2024 ``jurisdiction``-only documents), the
annotator (non-legal), per-stratum and weighted accuracy, and the verdict.

Files go to <work-dir>/validation_split/: split_validation_key.json (sample,
strata, population, seed, rule, sheet and text SHA-256) and
split_validation_sheet.csv. validation/ is never written.

Usage:
    python backend/corpus/split_validation.py population   # N_s after exclusions (counts only)
    python backend/corpus/split_validation.py sheet        # draws and writes the sheet once
    python backend/corpus/split_validation.py score --labels <labelled.csv> --out <report.md>
        # applies the rule above; reads the key and sheet, writes only --out
        # (outside the repository, never overwritten)
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import random
import re
import sys
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from corpus import sc_source  # noqa: E402
from corpus.pdf_pipeline import DIGITAL_HEADING, excluded_ids, load_dev_ids, load_records  # noqa: E402
from corpus.validation import DEFAULT_SEED, _body_start, stratified_bootstrap, wilson  # noqa: E402

REPO_ROOT = BACKEND_DIR.parent

SPLIT_METHOD = "jurisdiction+digital_heading"
SEED = DEFAULT_SEED + 4  # 20261131
STRATA = ("judge_line", "no_judge_line")
QUOTAS = {"judge_line": 30, "no_judge_line": 10}
ACCEPTANCE = {"weighted_split_accuracy": 0.90}
BOOTSTRAP_RESAMPLES = 10_000
SHEET_COLUMNS = ("item", "doc_id", "title", "pdf_url", "body_starts_with", "split_correct", "notes")
OUT_DIR = "validation_split"
SHEET_NAME = "split_validation_sheet.csv"
KEY_NAME = "split_validation_key.json"
TEMPLATE_PATH = Path(__file__).with_name("split_validation_report_template.md")
JUDGE_LINE = re.compile(r",[ \t]*(?:J|CJI)\.?[ \t]*:?[ \t]*$")  # "Abhay S. Oka, J." / "Sanjiv Khanna, CJI."


def stratum(record: dict[str, Any]) -> str:
    first = next((line.strip() for line in record.get("body", "").splitlines() if line.strip()), "")
    return "judge_line" if JUDGE_LINE.search(first) else "no_judge_line"


def _eligible(work_dir: Path, dev_path: Path | None) -> tuple[dict[str, list[str]], dict[str, int], dict, dict]:
    """(doc_ids per stratum, exclusion counts, candidate metadata, raw text bytes). Read only."""
    candidates = {r["doc_id"]: r for r in load_records(work_dir / "candidates.jsonl")}
    failed = excluded_ids(work_dir)
    dev = load_dev_ids(dev_path) if dev_path else load_dev_ids()
    key = json.loads((work_dir / "validation" / "validation_key.json").read_text(encoding="utf-8"))
    sample = {i["doc_id"] for i in key.get("sample", [])}
    calibration = {i["doc_id"] for i in key.get("calibration", [])}
    members: dict[str, list[str]] = {s: [] for s in STRATA}
    excluded = {"dev_documents": 0, "validation_sample": 0, "calibration": 0, "failed_or_unextracted": 0}
    raw: dict[str, bytes] = {}
    for doc_id in sorted(candidates):
        path = work_dir / "text" / f"{doc_id}.json"
        data = path.read_bytes() if path.is_file() else None
        record = json.loads(data.decode("utf-8")) if data else None
        if doc_id in failed or record is None or record.get("error"):
            excluded["failed_or_unextracted"] += 1  # any candidate, whatever its split
            continue
        if record.get("split_method") != SPLIT_METHOD:
            continue
        if doc_id in dev:
            excluded["dev_documents"] += 1
        elif doc_id in sample:
            excluded["validation_sample"] += 1
        elif doc_id in calibration:
            excluded["calibration"] += 1
        else:
            members[stratum(record)].append(doc_id)
            raw[doc_id] = data
    return members, excluded, candidates, raw


def split_population(work_dir: Path, dev_path: Path | None = None) -> dict[str, Any]:
    """Stratum sizes N_s after the exclusions, and the exclusion counts. Counts only."""
    members, excluded, _, _ = _eligible(work_dir, dev_path)
    return {"split_method": SPLIT_METHOD, "seed": SEED,
            "population": {s: len(members[s]) for s in STRATA}, "excluded": excluded}


def make_split_sheet(work_dir: Path, dev_path: Path | None = None,
                     out: Callable[[str], None] = print) -> dict[str, Any]:
    """Draw the pre-registered sample and write the minimal blind sheet and its key, once."""
    target = work_dir / OUT_DIR
    sheet_path, key_path = target / SHEET_NAME, target / KEY_NAME
    existing = [str(p) for p in (sheet_path, key_path) if p.exists()]
    if existing:
        raise ValueError(f"refusing to overwrite {existing}")
    members, excluded, candidates, raw = _eligible(work_dir, dev_path)
    rng = random.Random(SEED)
    sample = []
    for s in STRATA:
        ids = sorted(members[s])
        rng.shuffle(ids)
        sample += [{"doc_id": d, "stratum": s} for d in ids[: QUOTAS[s]]]
    rows = list(sample)
    rng.shuffle(rows)  # blind: strata cannot be read off the order

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=SHEET_COLUMNS, restval="")
    writer.writeheader()
    for i, item in enumerate(rows, start=1):
        meta = candidates.get(item["doc_id"], {})
        record = json.loads(raw[item["doc_id"]].decode("utf-8"))
        writer.writerow({"item": i, "doc_id": item["doc_id"], "title": meta.get("title", ""),
                         "pdf_url": meta.get("pdf_url", ""), "body_starts_with": _body_start(record)})
    sheet = buf.getvalue().encode("utf-8")
    population = {s: len(members[s]) for s in STRATA}
    key = {
        "seed": SEED, "split_method": SPLIT_METHOD,
        "rule": {"split_method": SPLIT_METHOD, "pattern": DIGITAL_HEADING.pattern},
        "strata": {"judge_line": "first non-empty body line ends with ', J.' or ', CJI.' (optionally ':')",
                   "no_judge_line": "anything else"},
        "quotas": QUOTAS, "population": population,
        "short_strata": [s for s in STRATA if population[s] < QUOTAS[s]], "excluded": excluded,
        "acceptance": ACCEPTANCE, "acceptance_on": "weighted pooled point estimate",
        "bootstrap_resamples": BOOTSTRAP_RESAMPLES, "annotator": "non-legal (project author)",
        "sample": sample,
        "sheet_sha256": hashlib.sha256(sheet).hexdigest(),
        "text_sha256": {i["doc_id"]: hashlib.sha256(raw[i["doc_id"]]).hexdigest()
                        for i in sorted(sample, key=lambda i: i["doc_id"])},
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    target.mkdir(parents=True, exist_ok=True)
    key_path.write_text(json.dumps(key, indent=1) + "\n", encoding="utf-8")
    sheet_path.write_bytes(sheet)
    counts = ", ".join(f"{s} {sum(i['stratum'] == s for i in sample)}" for s in STRATA)
    out(f"Wrote {sheet_path}: {len(sample)} documents ({counts})")
    return key


# --- score ---------------------------------------------------------------------

NOT_RECORDED = "NOT RECORDED"
SPLIT_VALUES = ("yes", "no", "na")
NOT_ACCEPTED = ("NOT ACCEPTED: these documents become development documents and any further change is "
                "validated on a fresh draw")


def _inside(path: Path, root: Path) -> bool:
    p, r = os.path.normcase(str(path.resolve())), os.path.normcase(str(root.resolve()))
    return p == r or p.startswith(r.rstrip(os.sep) + os.sep)


def read_split_labels(path: Path, data: bytes) -> dict[str, dict[str, str]]:
    """{doc_id: {"split_correct", "notes"}} from the labelled sheet's bytes (utf-8-sig).

    doc_id is stripped of surrounding spaces only (case kept); split_correct is
    stripped and lowercased and must be yes, no or na. Duplicates are refused.
    """
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    missing_cols = [c for c in ("doc_id", "split_correct") if c not in (reader.fieldnames or [])]
    if missing_cols:
        raise ValueError(f"{path}: missing columns {missing_cols}")
    labels: dict[str, dict[str, str]] = {}
    for n, row in enumerate(reader, start=1):
        doc_id = (row.get("doc_id") or "").strip()
        if not doc_id:
            raise ValueError(f"{path} row {n}: empty doc_id")
        if doc_id in labels:
            raise ValueError(f"{path} row {n}: duplicate doc_id {doc_id}")
        raw = row.get("split_correct") or ""
        value = raw.strip().lower()
        if value not in SPLIT_VALUES:
            raise ValueError(f"{path} row {n} ({doc_id}): split_correct must be yes, no or na, got {raw!r}")
        labels[doc_id] = {"split_correct": value, "notes": " ".join((row.get("notes") or "").split())}
    return labels


def _weighted(groups: dict[str, list[bool]], population: dict[str, int]) -> dict[str, float | None]:
    """Pre-registered pooled accuracy: sum(N_s * acc_s) / sum(N_s)."""
    if any(not groups[s] for s in STRATA):
        return {"weighted": None}
    return {"weighted": sum(population[s] * sum(groups[s]) / len(groups[s]) for s in STRATA)
            / sum(population[s] for s in STRATA)}


def score_split(work_dir: Path, labels_path: Path, out_path: Path,
                out: Callable[[str], None] = print) -> dict[str, Any]:
    """Score the labelled split sheet against the key; write the report to ``out_path`` once.

    Reads (never writes) the key, the blank sheet and the labels. Refuses an
    ``out_path`` inside the repository or one that already exists.
    """
    out_path = out_path.expanduser()
    if _inside(out_path, REPO_ROOT):
        raise ValueError(f"--out {out_path} is inside the repository {REPO_ROOT}; write the report outside it")
    if out_path.exists():
        raise ValueError(f"refusing to overwrite {out_path}")
    target = work_dir / OUT_DIR
    key = json.loads((target / KEY_NAME).read_text(encoding="utf-8"))
    sheet_sha = hashlib.sha256((target / SHEET_NAME).read_bytes()).hexdigest()
    if sheet_sha != key["sheet_sha256"]:
        raise ValueError(f"{target / SHEET_NAME}: SHA-256 {sheet_sha} does not match the key's {key['sheet_sha256']}")
    data = labels_path.read_bytes()
    labels_sha = hashlib.sha256(data).hexdigest()
    labels = read_split_labels(labels_path, data)
    strata = {i["doc_id"]: i["stratum"] for i in key["sample"]}
    missing = sorted(set(strata) - set(labels))
    unexpected = sorted(set(labels) - set(strata))
    if missing or unexpected:
        raise ValueError(f"{labels_path}: doc_ids do not match the key ({len(strata)}): "
                         f"missing {missing}, unexpected {unexpected}")

    population = {s: int(key["population"][s]) for s in STRATA}
    groups = {s: [labels[d]["split_correct"] == "yes" for d in sorted(strata)
                  if strata[d] == s and labels[d]["split_correct"] != "na"] for s in STRATA}
    empty = [s for s in STRATA if not groups[s]]
    if empty:
        raise ValueError(f"no judged (yes/no) documents in strata {empty}; the weighted accuracy is undefined")
    na = sum(v["split_correct"] == "na" for v in labels.values())
    per_stratum = {s: {"N": population[s], "judged": len(groups[s]), "correct": sum(groups[s]),
                       "accuracy": round(sum(groups[s]) / len(groups[s]), 4),
                       "ci": wilson(sum(groups[s]), len(groups[s]))} for s in STRATA}
    point = _weighted(groups, population)["weighted"]
    boot = stratified_bootstrap(groups, lambda g: _weighted(g, population), SEED, BOOTSTRAP_RESAMPLES)["weighted"]
    accepted = point >= ACCEPTANCE["weighted_split_accuracy"]  # point estimate, as pre-registered
    verdict = "ACCEPTED" if accepted else NOT_ACCEPTED
    no_ids = sorted(d for d, v in labels.items() if v["split_correct"] == "no")
    notes = [f"{d}: {labels[d]['notes']}" for d in sorted(labels) if labels[d]["notes"]]
    scored_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    result = {"verdict": verdict, "accepted": accepted, "weighted": round(point, 4), "weighted_ci": boot["ci"],
              "per_stratum": per_stratum, "na": na, "no_ids": no_ids, "labels_sha256": labels_sha,
              "sheet_sha256": sheet_sha, "scored_at": scored_at}

    from string import Template

    rows = "\n".join(f"| {s} | {m['N']} | {m['judged']} | {m['correct']} | {m['accuracy']} {m['ci']} |"
                     for s, m in per_stratum.items())
    report = Template(TEMPLATE_PATH.read_text(encoding="utf-8")).substitute(
        seed=SEED, scored_at=scored_at, population=json.dumps(population),
        excluded=json.dumps(key.get("excluded", NOT_RECORDED)), quotas=json.dumps(key.get("quotas", QUOTAS)),
        short_strata=json.dumps(key.get("short_strata", NOT_RECORDED)), resamples=BOOTSTRAP_RESAMPLES,
        label_dates=NOT_RECORDED, changed_by_year=NOT_RECORDED, split_counts=NOT_RECORDED,
        diff_check=NOT_RECORDED, inclusion_check=NOT_RECORDED, residual=NOT_RECORDED,
        stratum_rows=rows, weighted=f"{result['weighted']} {boot['ci']}", verdict=verdict,
        labels_sha256=labels_sha, judged=sum(m["judged"] for m in per_stratum.values()), na_count=na,
        no_ids=", ".join(no_ids) if no_ids else "none",
        notes=("\n" + "\n".join(f"  - {n}" for n in notes)) if notes else "none")
    with out_path.open("x", encoding="utf-8", newline="\n") as f:  # "x": never overwrite
        f.write(report)

    out(verdict)
    out(f"Weighted split accuracy: {result['weighted']} (95% stratified bootstrap {boot['ci']}, "
        f"{BOOTSTRAP_RESAMPLES} resamples, seed {SEED}); threshold {ACCEPTANCE['weighted_split_accuracy']}")
    for s, m in per_stratum.items():
        out(f"  {s}: {m['correct']}/{m['judged']} = {m['accuracy']} (95% Wilson {m['ci']}), N_s {m['N']}")
    out(f"Judged (yes/no): {sum(m['judged'] for m in per_stratum.values())}; na: {na}")
    out(f"Labels SHA-256: {labels_sha}")
    out(f"Wrote {out_path}")
    return result


def main(argv: list[str] | None = None, out: Callable[[str], None] = print) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--work-dir", type=Path, default=sc_source.DEFAULT_WORK_DIR)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in (("population", "stratum sizes after exclusions (counts only)"),
                       ("sheet", "draw the pre-registered sample and write the sheet once")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--dev-docs", type=Path, default=None, help="default corpus/dev_docs.json")
    p = sub.add_parser("score", help="score the labelled sheet against the key and write the report once")
    p.add_argument("--labels", type=Path, required=True, help="the labelled split_validation_sheet CSV")
    p.add_argument("--out", type=Path, required=True, help="report path: outside the repository, must not exist")
    args = parser.parse_args(argv)
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    work_dir = args.work_dir.expanduser()
    if args.command == "population":
        out(json.dumps(split_population(work_dir, args.dev_docs)))
    elif args.command == "score":
        score_split(work_dir, args.labels.expanduser(), args.out, out)
    else:
        make_split_sheet(work_dir, args.dev_docs, out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
