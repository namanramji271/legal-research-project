"""Build the corpus v2 gold pool exactly as gold_spec_v2.md section 5 pre-registers it.

- Refuses unless backend/eval/gold_v2/questions_v2.json is byte-identical to the file at tag
  gold-v2-freeze, and the file passes eval/gold_v2_questions.validate.
- 24 runs: 4 systems (BM25, BM25 + stopwords, MiniLM, BGE-M3) x headnote exclude/include x the ipc, bns
  and plain phrasings. Each run retrieves 100 chunks (dense: distance_threshold=None; BM25: positive
  scores only). Results are mapped back to chunk ids through the v2 chunk files, by (case_name, text).
- Chunks collapse to cases by first occurrence. The pool per need is the union of the top 5 cases of all
  24 runs. Refuses if any run, or any need in a run, is missing.
- Best chunk per (need, case): the case's chunk with the best chunk rank in any run (all appearances,
  not only top-5 ones); ties go to the earlier run in RUN_IDS order, then the smaller chunk_id.
- Writes pool_v2.json (needs, pooled cases, the top-5 runs and ranks of each case, best chunk) and
  runs_v2.json (every run's ranked chunk ids, kept for scoring) to ~/.cache/legal-research/gold_v2/,
  never inside the repo, and never overwrites. Prints counts only, never which run retrieved what.
- If the pool exceeds ROW_LIMIT rows it says so and exits 2; nothing is changed automatically.

Usage (from the repository root):
    python backend/eval/build_pool_v2.py [--out-dir DIR]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

EVAL_DIR = Path(__file__).resolve().parent
BACKEND_DIR = EVAL_DIR.parent
REPO_DIR = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import config  # noqa: E402
from corpus.v2_records import read_chunks  # noqa: E402
from eval import gold_v2_questions as gq  # noqa: E402

FREEZE_TAG = "gold-v2-freeze"
QUESTIONS_REPO_PATH = "backend/eval/gold_v2/questions_v2.json"
SYSTEMS = ("bm25", "bm25_stopwords", "minilm", "bge_m3")
HEADNOTES = ("exclude", "include")
RUN_IDS = tuple(f"{s}|{h}|{p}" for s in SYSTEMS for h in HEADNOTES for p in gq.PHRASINGS)
CHUNK_DEPTH = 100
POOL_DEPTH = 5
ROW_LIMIT = 650
DEFAULT_OUT_DIR = Path.home() / ".cache" / "legal-research" / "gold_v2"
POOL_NAME = "pool_v2.json"
RUNS_NAME = "runs_v2.json"

Retriever = Callable[[str, str, str], list[dict[str, Any]]]  # (system, headnote, query) -> chunk results


class PoolError(Exception):
    """A refused or failed pool step; nothing is written."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _git(*args: str) -> bytes:
    try:
        return subprocess.run(["git", *args], cwd=REPO_DIR, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        raise PoolError(f"git {' '.join(args)} failed: {exc}") from exc


def git_tag_bytes(tag: str, repo_path: str) -> bytes:
    return _git("show", f"{tag}:{repo_path}")


def check_frozen(questions_path: Path = gq.QUESTIONS_PATH,
                 read_tag: Callable[[str, str], bytes] = git_tag_bytes) -> dict[str, Any]:
    """The validated question file, refusing unless it is byte-identical to the frozen tag."""
    data = questions_path.read_bytes()
    if data != read_tag(FREEZE_TAG, QUESTIONS_REPO_PATH):
        raise PoolError(f"{questions_path.name} differs from {QUESTIONS_REPO_PATH} at tag {FREEZE_TAG}")
    try:
        doc = gq.validate(json.loads(data.decode("utf-8")))
    except gq.QuestionsError as exc:
        raise PoolError(str(exc)) from exc
    return {"doc": doc, "sha256": sha256_bytes(data)}


def doc_id_of(chunk_id: str) -> str:
    doc_id, sep, index = chunk_id.rpartition("_c")
    if not sep or not index.isdigit():
        raise PoolError(f"not a v2 chunk id: {chunk_id!r}")
    return doc_id


class ChunkIndex:
    """(case_name, text) -> chunk_id for one headnote variant; refuses ambiguous keys."""

    def __init__(self, records: list[dict[str, Any]]) -> None:
        self.by_key: dict[tuple[str, str], str] = {}
        for r in records:
            key = (r["case_name"], r["text"])
            if key in self.by_key:
                raise PoolError(f"two chunks share case_name and text: {self.by_key[key]}, {r['chunk_id']}")
            self.by_key[key] = r["chunk_id"]

    @classmethod
    def for_variant(cls, headnote: str) -> "ChunkIndex":
        return cls(read_chunks(config.corpus_paths("v2", headnote).chunks))

    def chunk_id(self, result: dict[str, Any]) -> str:
        key = (result.get("case_name", ""), result.get("chunk_text", ""))
        if key not in self.by_key:
            raise PoolError(f"a result does not match any chunk of the chunk file ({key[0]!r})")
        return self.by_key[key]


def production_retriever() -> Retriever:
    """The systems as served: search.py and bm25_search.py on corpus v2, one headnote variant per call."""
    import bm25_search
    import search
    from explainability import STOPWORDS

    def retrieve(system: str, headnote: str, query: str) -> list[dict[str, Any]]:
        previous = config.SETTINGS
        config.SETTINGS = config.load_settings({"CORPUS_VERSION": "v2", "CORPUS_HEADNOTE": headnote})
        try:
            if system == "bm25":
                return bm25_search.bm25_search_chunks(query, n_chunks=CHUNK_DEPTH)
            if system == "bm25_stopwords":
                return bm25_search.bm25_search_chunks(query, n_chunks=CHUNK_DEPTH, stopwords=STOPWORDS)
            if system == "minilm":
                return search.search_judgments(query, n_results=CHUNK_DEPTH, distance_threshold=None)
            if system == "bge_m3":
                return search.search_judgments_bge(query, n_results=CHUNK_DEPTH, distance_threshold=None)
            raise PoolError(f"unknown system {system!r}")
        finally:
            config.SETTINGS = previous

    return retrieve


def run_all(doc: dict[str, Any], retrieve: Retriever, indexes: dict[str, ChunkIndex],
            progress: Callable[[str], None] = lambda _: None) -> dict[str, dict[str, list[str]]]:
    """{run_id: {need_id: ranked chunk ids}} for all 24 runs."""
    runs: dict[str, dict[str, list[str]]] = {}
    for run_id in RUN_IDS:
        system, headnote, phrasing = run_id.split("|")
        runs[run_id] = {}
        for need in doc["needs"]:
            results = retrieve(system, headnote, need["phrasings"][phrasing])
            ids = [indexes[headnote].chunk_id(r) for r in results[:CHUNK_DEPTH]]
            if len(ids) != len(set(ids)):
                raise PoolError(f"{run_id} {need['id']}: a chunk is ranked twice")
            runs[run_id][need["id"]] = ids
        progress(run_id)
    return runs


def collapse(chunk_ids: list[str]) -> list[tuple[str, str, int]]:
    """(doc_id, chunk_id, chunk_rank) per case in case-rank order: each case's first chunk."""
    seen: set[str] = set()
    cases = []
    for rank, chunk_id in enumerate(chunk_ids, start=1):
        doc_id = doc_id_of(chunk_id)
        if doc_id not in seen:
            seen.add(doc_id)
            cases.append((doc_id, chunk_id, rank))
    return cases


def build_pool(doc: dict[str, Any], runs: dict[str, dict[str, list[str]]]) -> dict[str, Any]:
    missing_runs = [r for r in RUN_IDS if r not in runs]
    unexpected = sorted(set(runs) - set(RUN_IDS))
    if missing_runs or unexpected:
        raise PoolError(f"runs missing: {missing_runs}; unexpected: {unexpected}")
    need_ids = [n["id"] for n in doc["needs"]]
    gaps = [f"{r} {n}" for r in RUN_IDS for n in need_ids if n not in runs[r]]
    if gaps:
        raise PoolError(f"{len(gaps)} (run, need) results missing, e.g. {gaps[:3]}")
    needs: dict[str, Any] = {}
    for need in doc["needs"]:
        appearances: dict[str, list[dict[str, Any]]] = {}
        for order, run_id in enumerate(RUN_IDS):
            for case_rank, (doc_id, chunk_id, chunk_rank) in enumerate(collapse(runs[run_id][need["id"]]), 1):
                appearances.setdefault(doc_id, []).append({"run": run_id, "order": order, "case_rank": case_rank,
                                                           "chunk_rank": chunk_rank, "chunk_id": chunk_id})
        cases = []
        for doc_id in sorted(appearances):
            apps = appearances[doc_id]
            top = [a for a in apps if a["case_rank"] <= POOL_DEPTH]
            if not top:
                continue
            best = min(apps, key=lambda a: (a["chunk_rank"], a["order"], a["chunk_id"]))
            cases.append({
                "doc_id": doc_id,
                "best_chunk": {"chunk_id": best["chunk_id"], "headnote": best["run"].split("|")[1]},
                "top5": [{k: a[k] for k in ("run", "case_rank", "chunk_rank")} for a in top],
            })
        needs[need["id"]] = {"split": need["split"], "cases": cases}
    rows = {nid: len(v["cases"]) for nid, v in needs.items()}
    total = sum(rows.values())
    return {"needs": needs, "counts": {
        "rows_per_need": rows, "total_rows": total,
        "dev_rows": sum(rows[n["id"]] for n in doc["needs"] if n["split"] == "dev"),
        "test_rows": sum(rows[n["id"]] for n in doc["needs"] if n["split"] == "test"),
        "row_limit": ROW_LIMIT, "over_limit": total > ROW_LIMIT}}


def _json_bytes(obj: Any) -> bytes:
    return (json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def write_outputs(out_dir: Path, pool: dict[str, Any], runs: dict[str, Any], meta: dict[str, Any]) -> dict[str, Path]:
    out_dir = out_dir.expanduser().resolve()
    if out_dir.is_relative_to(REPO_DIR.resolve()):
        raise PoolError(f"refusing to write the pool inside the repository: {out_dir}")
    paths = {"pool": out_dir / POOL_NAME, "runs": out_dir / RUNS_NAME}
    existing = [str(p) for p in paths.values() if p.exists()]
    if existing:
        raise PoolError(f"refusing to overwrite: {existing}")
    out_dir.mkdir(parents=True, exist_ok=True)
    paths["runs"].write_bytes(_json_bytes({**meta, "runs": runs}))
    paths["pool"].write_bytes(_json_bytes({**meta, **pool, "runs_sha256": sha256_bytes(paths["runs"].read_bytes())}))
    return paths


def metadata(frozen: dict[str, Any]) -> dict[str, Any]:
    manifest = json.loads((BACKEND_DIR / "corpus" / "v2_build_manifest.json").read_text(encoding="utf-8"))
    return {
        "spec": "backend/eval/gold_v2/gold_spec_v2.md section 5",
        "questions_sha256": frozen["sha256"], "freeze_tag": FREEZE_TAG,
        "freeze_commit": _git("rev-parse", f"{FREEZE_TAG}^{{commit}}").decode().strip(),
        "git_head": _git("rev-parse", "HEAD").decode().strip(),
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "run_ids": list(RUN_IDS), "chunk_depth": CHUNK_DEPTH, "pool_depth": POOL_DEPTH,
        "chunk_files_sha256": {v: manifest["variants"][v]["sha256"] for v in HEADNOTES},
    }


def report(counts: dict[str, Any], out: Callable[[str], None] = print) -> None:
    for need_id, rows in sorted(counts["rows_per_need"].items()):
        out(f"{need_id}: {rows}")
    out(f"total rows: {counts['total_rows']} (dev {counts['dev_rows']}, test {counts['test_rows']})")
    if counts["over_limit"]:
        out(f"STOP: the pool exceeds {counts['row_limit']} rows. Report it before building any sheet.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        frozen = check_frozen()
        indexes = {h: ChunkIndex.for_variant(h) for h in HEADNOTES}
        runs = run_all(frozen["doc"], production_retriever(), indexes,
                       progress=lambda run_id: print(f"run {RUN_IDS.index(run_id) + 1}/{len(RUN_IDS)} done",
                                                     file=sys.stderr))
        pool = build_pool(frozen["doc"], runs)
        paths = write_outputs(args.out_dir, pool, runs, metadata(frozen))
    except PoolError as exc:
        print(f"STOP: {exc}", file=sys.stderr)
        return 1
    report(pool["counts"])
    print(f"wrote {paths['pool']} and {paths['runs']}")
    return 2 if pool["counts"]["over_limit"] else 0


if __name__ == "__main__":
    sys.exit(main())
