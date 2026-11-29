"""Build the corpus v2 judging sheets from pool_v2.json (gold_spec_v2.md section 6).

- One row per pooled (need, case). Needs in seeded order, then cases in seeded order within each need:
  one random.Random(20261133); need ids sorted then shuffled; then, need by need, the need's doc ids
  sorted then shuffled. row_id R0001... follows that order.
- Columns (spec section 6): row_id, need_id, need (phrasing and relevance rules), title, citation,
  year, headnote, best_chunk, relevance_A, notes_A, needed_full_text_A, relevance_B, notes_B. No system,
  rank or document type. The headnote cell starts with the case's full-text file
  (fulltext/<doc_id>.txt); a headnote past 32,000 characters is cut with a visible marker.
- Annotators: the first 3 test needs in sheet order are shared; the other needs alternate Venkatesh,
  Naman, ... in sheet order. Each person's sheet holds their needs plus the shared ones, in sheet order.
- Relevance cells offer a 0/1/2 dropdown (needed_full_text_A: yes/no). Text is written as Unicode xlsx
  cells, so nothing passes through a CSV code page.
- Refuses a pool above 650 rows, a pool built from a different questions file, and any existing output.
  Writes only to ~/.cache/legal-research/gold_v2/ (or --out-dir outside the repo).
- --split test builds the test needs only (Deviations, 2026-11-29). The seeded need and case orders are
  the same as in a full build (dev needs still draw from the generator; their rows are left out), and
  the alternation runs over the included needs. A row count above 650 is built only when it equals
  --approved-rows, the count logged under Deviations.

Usage (from the repository root):
    python backend/eval/build_judging_sheet_v2.py [--out-dir DIR] [--split test --approved-rows N]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path
from typing import Any

EVAL_DIR = Path(__file__).resolve().parent
BACKEND_DIR = EVAL_DIR.parent
REPO_DIR = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from openpyxl import Workbook  # noqa: E402
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE  # noqa: E402
from openpyxl.styles import Alignment, Font  # noqa: E402
from openpyxl.worksheet.datavalidation import DataValidation  # noqa: E402

import config  # noqa: E402
from corpus.v2_records import read_chunks  # noqa: E402
from eval import gold_v2_questions as gq  # noqa: E402

SHEET_SEED = 20261133
SHARED_TEST_NEEDS = 3
ANNOTATORS = ("venkatesh", "naman")
ROW_LIMIT = 650
HEADNOTE_LIMIT = 32_000
TRUNCATION_MARKER = "\n[... headnote truncated at 32,000 characters; read the rest in the full text file]"
COLUMNS = ("row_id", "need_id", "need", "title", "citation", "year", "headnote", "best_chunk",
           "relevance_A", "notes_A", "needed_full_text_A", "relevance_B", "notes_B")
WIDTHS = {"row_id": 8, "need_id": 8, "need": 60, "title": 30, "citation": 18, "year": 6, "headnote": 90,
          "best_chunk": 90, "relevance_A": 11, "notes_A": 30, "needed_full_text_A": 12, "relevance_B": 11,
          "notes_B": 30}
DEFAULT_OUT_DIR = Path.home() / ".cache" / "legal-research" / "gold_v2"
POOL_NAME = "pool_v2.json"
ROWS_NAME = "sheet_rows_v2.json"


class SheetError(Exception):
    """A refused sheet build; nothing is written."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def clean_cell(text: str) -> tuple[str, int]:
    """Text without the control characters xlsx cannot hold, and how many were removed."""
    cleaned, removed = ILLEGAL_CHARACTERS_RE.subn("", text)
    return cleaned, removed


def included(doc: dict[str, Any], split: str | None) -> set[str]:
    """Need ids in the build: all needs, or those of one split."""
    if split not in (None, "dev", "test"):
        raise SheetError(f"unknown split: {split}")
    return {n["id"] for n in doc["needs"] if split is None or n["split"] == split}


def sheet_order(doc: dict[str, Any], pool: dict[str, Any], seed: int = SHEET_SEED,
                split: str | None = None) -> list[tuple[str, str]]:
    """(need_id, doc_id) in sheet order. Left-out needs still draw from the generator, so the included
    needs keep the order they have in a full build."""
    keep = included(doc, split)
    rng = random.Random(seed)
    need_ids = sorted(n["id"] for n in doc["needs"])
    rng.shuffle(need_ids)
    order = []
    for need_id in need_ids:
        doc_ids = sorted(c["doc_id"] for c in pool["needs"][need_id]["cases"])
        rng.shuffle(doc_ids)
        if need_id in keep:
            order += [(need_id, d) for d in doc_ids]
    return order


def need_order(doc: dict[str, Any], seed: int = SHEET_SEED) -> list[str]:
    rng = random.Random(seed)
    need_ids = sorted(n["id"] for n in doc["needs"])
    rng.shuffle(need_ids)
    return need_ids


def assign(doc: dict[str, Any], seed: int = SHEET_SEED, only: str | None = None) -> dict[str, Any]:
    """Shared needs (the first 3 test needs in sheet order) and the alternating assignment of the rest
    (over the included needs only)."""
    split = {n["id"]: n["split"] for n in doc["needs"]}
    keep = included(doc, only)
    order = [n for n in need_order(doc, seed) if n in keep]
    shared = [n for n in order if split[n] == "test"][:SHARED_TEST_NEEDS]
    owners = {}
    for i, need_id in enumerate(n for n in order if n not in shared):
        owners[need_id] = ANNOTATORS[i % len(ANNOTATORS)]
    return {"need_order": order, "shared": shared, "owner": owners,
            "needs": {a: [n for n in order if n in shared or owners.get(n) == a] for a in ANNOTATORS}}


def need_text(need: dict[str, Any]) -> str:
    rel = need["relevance"]
    return (f"{need['id']}: {need['phrasings']['ipc']}\nIn plain words: {need['phrasings']['plain']}\n\n"
            f"2 = {rel['2']}\n1 = {rel['1']}\n0 = {rel['0']}")


def headnote_text(doc_id: str, headnote: str) -> str:
    if len(headnote) > HEADNOTE_LIMIT:
        headnote = headnote[:HEADNOTE_LIMIT] + TRUNCATION_MARKER
    return f"Full text: fulltext/{doc_id}.txt\n\n{headnote}"


def build_rows(doc: dict[str, Any], pool: dict[str, Any], judgments: dict[str, dict[str, Any]],
               chunks: dict[tuple[str, str], str], split: str | None = None) -> tuple[list[dict[str, Any]], int]:
    """Sheet rows in sheet order, and the number of control characters removed."""
    needs = gq.needs_by_id(doc)
    best = {(nid, c["doc_id"]): c["best_chunk"] for nid, v in pool["needs"].items() for c in v["cases"]}
    rows, removed = [], 0
    for i, (need_id, doc_id) in enumerate(sheet_order(doc, pool, split=split), start=1):
        j = judgments.get(doc_id)
        if j is None:
            raise SheetError(f"{doc_id} is not in the v2 judgments file")
        b = best[(need_id, doc_id)]
        chunk = chunks.get((b["headnote"], b["chunk_id"]))
        if chunk is None:
            raise SheetError(f"best chunk {b['chunk_id']} ({b['headnote']}) is not in the chunk file")
        values = {"row_id": f"R{i:04d}", "need_id": need_id, "need": need_text(needs[need_id]),
                  "title": j["title"], "citation": j["citation"], "year": j["year"],
                  "headnote": headnote_text(doc_id, j["headnote"]), "best_chunk": chunk}
        for key, value in values.items():
            if isinstance(value, str):
                values[key], n = clean_cell(value)
                removed += n
        rows.append({**values, "doc_id": doc_id})
    return rows, removed


def write_sheet(path: Path, rows: list[dict[str, Any]], annotator: str, about: dict[str, Any]) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "judging"
    ws.append(list(COLUMNS))
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for r in rows:
        ws.append([r.get(c) for c in COLUMNS])
    last = len(rows) + 1
    for idx, col in enumerate(COLUMNS, start=1):
        letter = ws.cell(row=1, column=idx).column_letter
        ws.column_dimensions[letter].width = WIDTHS[col]
    wrap = Alignment(wrap_text=True, vertical="top")
    for row in ws.iter_rows(min_row=2, max_row=last):
        for cell in row:
            cell.alignment = wrap
    ws.freeze_panes = "C2"
    letters = {c: ws.cell(row=1, column=i).column_letter for i, c in enumerate(COLUMNS, start=1)}
    grades = DataValidation(type="list", formula1='"0,1,2"', allow_blank=True, showErrorMessage=True,
                            errorTitle="Relevance", error="Enter 0, 1 or 2.")
    flags = DataValidation(type="list", formula1='"yes,no"', allow_blank=True, showErrorMessage=True,
                           errorTitle="needed_full_text", error="Enter yes or no.")
    ws.add_data_validation(grades)
    ws.add_data_validation(flags)
    if rows:
        for col in ("relevance_A", "relevance_B"):
            grades.add(f"{letters[col]}2:{letters[col]}{last}")
        flags.add(f"{letters['needed_full_text_A']}2:{letters['needed_full_text_A']}{last}")
    info = wb.create_sheet("about")
    for key, value in {"annotator (column A)": annotator, **about}.items():
        info.append([key, value if isinstance(value, (str, int)) else json.dumps(value)])
    info.column_dimensions["A"].width = 28
    info.column_dimensions["B"].width = 90
    wb.save(path)


def full_text(j: dict[str, Any]) -> str:
    return (f"{j['title']}\n{j['citation']}\n\nHEADNOTE\n\n{j['headnote']}\n\nJUDGMENT\n\n{j['full_text']}\n")


def build_sheets(out_dir: Path, doc: dict[str, Any], pool: dict[str, Any], pool_sha256: str,
                 judgments: dict[str, dict[str, Any]], chunks: dict[tuple[str, str], str],
                 questions_sha256: str, split: str | None = None,
                 approved_rows: int | None = None) -> dict[str, Any]:
    out_dir = out_dir.expanduser().resolve()
    if out_dir.is_relative_to(REPO_DIR.resolve()):
        raise SheetError(f"refusing to write judging sheets inside the repository: {out_dir}")
    if pool.get("questions_sha256") != questions_sha256:
        raise SheetError("the pool was built from a different questions_v2.json")
    keep = included(doc, split)
    total = (pool["counts"]["total_rows"] if split is None
             else sum(len(pool["needs"][n]["cases"]) for n in keep))
    if total > ROW_LIMIT and total != approved_rows:
        raise SheetError(f"the pool has {total} rows (> {ROW_LIMIT}); report it before building any sheet"
                         + (f" (approved: {approved_rows})" if approved_rows is not None else ""))
    targets = {a: out_dir / f"judging_sheet_{a}.xlsx" for a in ANNOTATORS}
    others = [out_dir / ROWS_NAME, out_dir / "fulltext"]
    existing = [str(p) for p in [*targets.values(), *others] if p.exists()]
    if existing:
        raise SheetError(f"refusing to overwrite: {existing}")
    rows, removed = build_rows(doc, pool, judgments, chunks, split)
    if len(rows) != total:
        raise SheetError(f"{len(rows)} rows built for a pool of {total}")
    plan = assign(doc, only=split)
    about = {"sheet_seed": SHEET_SEED, "pool_sha256": pool_sha256, "questions_sha256": questions_sha256,
             "spec": "backend/eval/gold_v2/gold_spec_v2.md section 6", "guide": "judging_guide.md",
             "shared_needs": plan["shared"], "needs_built": split or "all",
             "approved_rows": approved_rows if approved_rows is not None else "none"}
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "fulltext").mkdir()
    for doc_id in sorted({r["doc_id"] for r in rows}):
        (out_dir / "fulltext" / f"{doc_id}.txt").write_bytes(full_text(judgments[doc_id]).encode("utf-8"))
    per_person = {}
    for annotator in ANNOTATORS:
        mine = [r for r in rows if r["need_id"] in plan["needs"][annotator]]
        write_sheet(targets[annotator], mine, annotator, {**about, "rows": len(mine)})
        per_person[annotator] = {"needs": plan["needs"][annotator], "rows": len(mine),
                                 "shared_rows": sum(r["need_id"] in plan["shared"] for r in mine)}
    row_map = {"pool_sha256": pool_sha256, "sheet_seed": SHEET_SEED, "split": split or "all",
               "approved_rows": approved_rows, "shared": plan["shared"],
               "owner": plan["owner"], "rows": [{"row_id": r["row_id"], "need_id": r["need_id"],
                                                 "doc_id": r["doc_id"]} for r in rows]}
    (out_dir / ROWS_NAME).write_bytes((json.dumps(row_map, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))
    return {"rows": len(rows), "control_characters_removed": removed, "plan": plan, "per_person": per_person,
            "files": {a: str(p) for a, p in targets.items()}}


def load_inputs(out_dir: Path) -> tuple[dict[str, Any], dict[str, Any], str, dict, dict, str]:
    questions = gq.QUESTIONS_PATH.read_bytes()
    doc = gq.validate(json.loads(questions.decode("utf-8")))
    pool_bytes = (out_dir / POOL_NAME).read_bytes()
    pool = json.loads(pool_bytes.decode("utf-8"))
    paths = config.corpus_paths("v2", "exclude")
    judgments = {}
    for line in paths.judgments.read_text(encoding="utf-8").splitlines():
        if line.strip():
            j = json.loads(line)
            judgments[j["doc_id"]] = j
    chunks = {(h, r["chunk_id"]): r["text"] for h in ("exclude", "include")
              for r in read_chunks(config.corpus_paths("v2", h).chunks)}
    return doc, pool, sha256_bytes(pool_bytes), judgments, chunks, sha256_bytes(questions)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--split", choices=("dev", "test"), help="build one split's needs only")
    parser.add_argument("--approved-rows", type=int, help="row count above 650 approved under Deviations")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    out_dir = args.out_dir.expanduser()
    try:
        doc, pool, pool_sha, judgments, chunks, q_sha = load_inputs(out_dir)
        result = build_sheets(out_dir, doc, pool, pool_sha, judgments, chunks, q_sha, args.split,
                              args.approved_rows)
    except (SheetError, gq.QuestionsError, FileNotFoundError) as exc:
        print(f"STOP: {exc}", file=sys.stderr)
        return 1
    print(f"rows: {result['rows']}; control characters removed: {result['control_characters_removed']}")
    print(f"shared needs: {result['plan']['shared']}")
    for annotator, info in result["per_person"].items():
        print(f"{annotator}: {info['rows']} rows ({info['shared_rows']} shared), needs {info['needs']}")
        print(f"  {result['files'][annotator]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
