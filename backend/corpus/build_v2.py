"""Build the corpus v2 files and indexes from the pre-registered selection.

Input: backend/corpus/selection/selected_500_ids.csv (doc_id, type, tier) and
the extracted text in the work dir (default ~/.cache/legal-research/sc_v2).
Output: only under backend/data/corpora/v2/ (gitignored), never a v1 file:

- chunks.jsonl            body only (CORPUS_HEADNOTE=exclude, the default)
- chunks_headnote.jsonl   headnote + body (CORPUS_HEADNOTE=include)
- judgments.jsonl         one record per document (the shape documents.py reads)
- MANIFEST.json           hashes and counts only, no text
- chroma_minilm[_headnote]/, chroma_bge[_headnote]/   the dense indexes

TEXT POLICY: the selection used the RAW extracted text; the index uses text
cleaned by corpus/text_clean.py (clean_v1); split words are not rejoined.
ipc_sections, groups and bns_sections are detector output on the raw text, as
in the selection, not gold labels.

Every command refuses to overwrite an existing output, refuses any target
outside backend/data/corpora/v2/ or inside a v1 location, and checks the v1
files' SHA-256 before and after.

Usage (from the repository root):
    python backend/corpus/build_v2.py chunks        # both chunk files, judgments.jsonl, MANIFEST.json
    python backend/corpus/build_v2.py verify        # read-only: rebuilds in memory, compares with disk and manifest
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import config  # noqa: E402
from corpus import sc_source  # noqa: E402
from corpus.ipc_detect import detect, include_sections  # noqa: E402
from corpus.selection import features  # noqa: E402
from corpus.text_clean import CLEANER, clean_v1  # noqa: E402
from corpus.v2_records import read_chunks  # noqa: E402

REPO_DIR = BACKEND_DIR.parent
IDS_PATH = BACKEND_DIR / "corpus" / "selection" / "selected_500_ids.csv"
CLEANER_SOURCE = BACKEND_DIR / "corpus" / "text_clean.py"
MANIFEST_NAME = "MANIFEST.json"
JUDGMENTS_NAME = "judgments.jsonl"
VARIANTS = ("exclude", "include")
COURT = "Supreme Court of India"
MAX_CHUNKS_PER_DOCUMENT = 1000  # chunk_id has 3 digits
TEXT_POLICY = ("The selection (corpus/selection.py) used the raw extracted text. The index uses text cleaned by "
               "corpus/text_clean.py (clean_v1). Split words are not rejoined. ipc_sections, groups and "
               "bns_sections are detector output on the raw text, as in the selection, not gold labels.")
CHUNKER = {"function": "scripts.build_embeddings.chunk_text", "chunk_size_tokens": 500,
           "overlap_tokens": 50, "tokens": "whitespace-delimited"}
DOC_ID = re.compile(r"(S_)?(\d{4})_(\d+)_(\d+)_(\d+)")


class BuildError(Exception):
    """A refused or failed build step; nothing further is written."""


# --- paths, v1 protection, hashing ---------------------------------------------------

def v2_root() -> Path:
    return config.corpus_paths("v2", "exclude").judgments.parent


def v1_locations() -> list[Path]:
    p = config.corpus_paths("v1")
    return [p.judgments, p.minilm_db, p.bge_db]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _tree_sha256(path: Path) -> str | None:
    """SHA-256 of a file, or of a directory as sorted 'relative path<TAB>sha256' lines; None if missing."""
    if path.is_file():
        return sha256_file(path)
    if path.is_dir():
        lines = [f"{p.relative_to(path).as_posix()}\t{sha256_file(p)}"
                 for p in sorted(path.rglob("*")) if p.is_file()]
        return sha256_bytes("\n".join(lines).encode("utf-8"))
    return None


def v1_hashes() -> dict[str, str | None]:
    base = config.DATA_DIR
    return {p.relative_to(base).as_posix() if p.is_relative_to(base) else p.as_posix(): _tree_sha256(p)
            for p in v1_locations()}


def check_v1_unchanged(before: dict[str, str | None]) -> dict[str, str | None]:
    after = v1_hashes()
    if after != before:
        changed = sorted(k for k in before if before.get(k) != after.get(k))
        raise BuildError(f"v1 files changed during the build: {changed}")
    return after


def guard_target(path: Path) -> Path:
    """``path`` resolved; it must lie under backend/data/corpora/v2/ and outside every v1 location."""
    resolved, root = path.resolve(), v2_root().resolve()
    if not resolved.is_relative_to(root):
        raise BuildError(f"refusing to write outside {root}: {resolved}")
    for v1 in v1_locations():
        v1r = v1.resolve()
        if resolved == v1r or resolved.is_relative_to(v1r) or v1r.is_relative_to(resolved):
            raise BuildError(f"refusing to write a v1 location: {resolved}")
    return resolved


def _write_atomic(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _jsonl(records: list[dict[str, Any]]) -> bytes:
    return "".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in records).encode("utf-8")


def manifest_bytes(manifest: dict[str, Any]) -> bytes:
    return (json.dumps(manifest, indent=1, sort_keys=True, ensure_ascii=True) + "\n").encode("utf-8")


def _git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=REPO_DIR, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


# --- inputs ---------------------------------------------------------------------------

def load_ids(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if not rows or list(rows[0]) != ["doc_id", "type", "tier"]:
        raise BuildError(f"{path.name}: expected columns doc_id,type,tier")
    ids = [r["doc_id"] for r in rows]
    if len(ids) != len(set(ids)):
        raise BuildError(f"{path.name}: duplicate doc_id")
    return rows


def load_metadata(work_dir: Path, wanted: set[str]) -> dict[str, dict[str, Any]]:
    """Listing metadata (title, citation, year, decision_date) for ``wanted`` from the census files."""
    meta: dict[str, dict[str, Any]] = {}
    for name in ("candidates.jsonl", "non_candidates.jsonl"):
        path = work_dir / name
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                if r["doc_id"] in wanted and r["doc_id"] not in meta:
                    meta[r["doc_id"]] = r
    return meta


def load_text(work_dir: Path, doc_id: str) -> tuple[dict[str, Any], str]:
    path = work_dir / "text" / f"{doc_id}.json"
    if not path.is_file():
        raise BuildError(f"no extracted text for {doc_id}")
    raw = path.read_bytes()
    record = json.loads(raw.decode("utf-8"))
    if record.get("error"):
        raise BuildError(f"extraction error recorded for {doc_id}")
    return record, sha256_bytes(raw)


# --- titles and citations ---------------------------------------------------------------

def citation_from_doc_id(doc_id: str) -> str | None:
    m = DOC_ID.fullmatch(doc_id)
    if not m:
        return None
    supp, year, volume, page = m.group(1), m.group(2), m.group(3), m.group(4)
    return f"[{year}] {'SUPP. ' if supp else ''}{volume} S.C.R. {page}"


def _mostly_upper(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c.isupper() for c in letters) >= 0.7 * len(letters)


def title_from_headnote(headnote: str) -> str | None:
    """'X versus Y' from the SCR title block (a 'v.' line between the parties, or 'X v. Y' on one line)."""
    lines = [line.strip() for line in clean_v1(headnote).splitlines() if line.strip()][:20]
    for i, line in enumerate(lines):
        if re.fullmatch(r"(?i)v(?:s|ersus)?\.?", line) and 0 < i < len(lines) - 1:
            return f"{lines[i - 1]} versus {lines[i + 1]}"
        m = re.fullmatch(r"(.{3,120}?)\s+(?:v\.?|vs\.?|versus)\s+(.{2,120})", line)
        if m and _mostly_upper(line):
            return f"{m.group(1)} versus {m.group(2)}"
    return None


# --- records ----------------------------------------------------------------------------

def _document(row: dict[str, str], meta: dict[str, Any] | None, text: dict[str, Any],
              sources: Counter) -> dict[str, Any]:
    doc_id = row["doc_id"]
    title = (meta or {}).get("title", "").strip()
    if title:
        sources["title:metadata"] += 1
    else:
        title = title_from_headnote(text.get("headnote", "")) or ""
        sources["title:headnote" if title else "title:doc_id"] += 1
        title = title or doc_id
    citation = (meta or {}).get("citation", "").strip()
    if citation:
        sources["citation:metadata"] += 1
    else:
        citation = citation_from_doc_id(doc_id) or ""
        sources["citation:doc_id" if citation else "citation:none"] += 1
    id_match = DOC_ID.fullmatch(doc_id)
    year = int((meta or {}).get("year") or (id_match.group(2) if id_match else 0))
    if not year:
        raise BuildError(f"{doc_id}: no year in the metadata or the doc_id")
    if row["type"] == "distractor":
        ipc, groups, bns = [], [], []
    else:
        ipc = include_sections(detect(text.get("body", "")), detect(text.get("headnote", "")))
        f = features(text, year)
        groups, bns = f["groups"], f["bns_sections"]
    return {
        "doc_id": doc_id, "type": row["type"], "tier": row["tier"], "title": title, "citation": citation,
        "case_name": f"{title} {citation}".strip(), "court": COURT, "year": year,
        "decision_date": (meta or {}).get("decision_date") or "", "ipc_sections": ipc, "groups": groups,
        "bns_sections": bns, "cleaning": CLEANER,
        "body": clean_v1(text.get("body", "")), "headnote_text": clean_v1(text.get("headnote", "")),
    }


def _chunk_text() -> Callable[[str], list[str]]:
    from scripts.build_embeddings import chunk_text

    return chunk_text


def _bm25_stats(texts: list[str]) -> dict[str, Any]:
    from bm25_search import _tokenize

    tokens = [_tokenize(t) for t in texts]
    return {"chunks": len(texts), "vocabulary": len({w for ts in tokens for w in ts}),
            "mean_tokens": round(sum(map(len, tokens)) / len(tokens), 2) if tokens else 0,
            "tokenizer": "bm25_search._tokenize ([a-z0-9]+ on lowercase text)", "persisted": False}


def compute(work_dir: Path, ids_path: Path = IDS_PATH) -> tuple[dict[str, bytes], dict[str, Any]]:
    """All v2 file contents and the manifest body, in memory. Reads only; writes nothing."""
    rows = load_ids(ids_path)
    meta = load_metadata(work_dir, {r["doc_id"] for r in rows})
    sources: Counter = Counter()
    docs, text_sha = [], {}
    for row in rows:
        text, sha = load_text(work_dir, row["doc_id"])
        text_sha[row["doc_id"]] = sha
        docs.append(_document(row, meta.get(row["doc_id"]), text, sources))
    names = Counter(d["case_name"] for d in docs)
    disambiguated = 0
    for d in docs:
        if names[d["case_name"]] > 1:
            d["case_name"] = f"{d['case_name']} ({d['doc_id']})"
            disambiguated += 1

    chunk_text = _chunk_text()
    files: dict[str, bytes] = {}
    variants: dict[str, Any] = {}
    paths = {v: config.corpus_paths("v2", v).chunks for v in VARIANTS}
    for variant in VARIANTS:
        records, max_chunks = [], 0
        for d in docs:
            body, head = d["body"], d["headnote_text"]
            source = f"{head}\n\n{body}" if variant == "include" and head.strip() else body
            pieces = chunk_text(source)
            if not pieces:
                raise BuildError(f"{d['doc_id']}: no chunks")
            if len(pieces) >= MAX_CHUNKS_PER_DOCUMENT:
                raise BuildError(f"{d['doc_id']}: {len(pieces)} chunks exceed the 3-digit chunk_id")
            max_chunks = max(max_chunks, len(pieces))
            for i, piece in enumerate(pieces):
                records.append({
                    "chunk_id": f"{d['doc_id']}_c{i:03d}", "doc_id": d["doc_id"], "chunk_index": i,
                    "n_chunks": len(pieces), "text": piece, "headnote": variant,
                    **{k: d[k] for k in ("case_name", "title", "citation", "court", "year", "decision_date",
                                         "ipc_sections", "groups", "bns_sections", "type", "tier", "cleaning")},
                })
        data = _jsonl(records)
        files[paths[variant].name] = data
        variants[variant] = {
            "file": paths[variant].name, "sha256": sha256_bytes(data), "rows": len(records),
            "documents": len(docs), "max_chunks_per_document": max_chunks,
            "chunk_ids_sha256": sha256_bytes("\n".join(r["chunk_id"] for r in records).encode("utf-8")),
            "bm25": _bm25_stats([r["text"] for r in records]),
        }
    judgments = [{"case_name": d["case_name"], "court": d["court"], "year": d["year"],
                  "ipc_sections": d["ipc_sections"], "full_text": d["body"], "headnote": d["headnote_text"],
                  **{k: d[k] for k in ("doc_id", "title", "citation", "decision_date", "type", "tier", "groups",
                                       "bns_sections", "cleaning")}} for d in docs]
    files[JUDGMENTS_NAME] = _jsonl(judgments)
    manifest = {
        "corpus": "v2", "text_policy": TEXT_POLICY, "cleaner": CLEANER,
        "cleaner_source_sha256": sha256_file(CLEANER_SOURCE), "chunker": CHUNKER,
        "selection_ids": {"file": "backend/corpus/selection/selected_500_ids.csv",
                          "sha256": sha256_file(ids_path), "rows": len(rows),
                          "types": dict(sorted(Counter(r["type"] for r in rows).items()))},
        "source_text_sha256": sha256_bytes("".join(f"{d}\t{s}\n" for d, s in sorted(text_sha.items())).encode()),
        "documents": len(docs), "fallbacks": dict(sorted(sources.items())),
        "case_name_disambiguated": disambiguated,
        "judgments": {"file": JUDGMENTS_NAME, "sha256": sha256_bytes(files[JUDGMENTS_NAME]), "rows": len(docs)},
        "variants": variants, "indexes": {},
    }
    return files, manifest


# --- commands -----------------------------------------------------------------------------

def read_manifest() -> dict[str, Any]:
    path = v2_root() / MANIFEST_NAME
    if not path.is_file():
        raise BuildError(f"{path} not found: run `build_v2.py chunks` first")
    return json.loads(path.read_text(encoding="utf-8"))


def write_manifest(manifest: dict[str, Any]) -> None:
    path = guard_target(v2_root() / MANIFEST_NAME)
    _write_atomic(path, manifest_bytes(manifest))


def add_manifest_section(key: str, value: dict[str, Any]) -> None:
    manifest = read_manifest()
    if key in manifest["indexes"]:
        raise BuildError(f"MANIFEST.json already records index {key!r}; refusing to overwrite it")
    manifest["indexes"][key] = value
    write_manifest(manifest)


def build_chunks(work_dir: Path, ids_path: Path = IDS_PATH, out: Callable[[str], None] = print) -> dict[str, Any]:
    root = v2_root()
    targets = [guard_target(root / name) for name in
               (*(config.corpus_paths("v2", v).chunks.name for v in VARIANTS), JUDGMENTS_NAME, MANIFEST_NAME)]
    existing = [str(p) for p in targets if p.exists()]
    if existing:
        raise BuildError(f"refusing to overwrite existing files: {existing}")
    before = v1_hashes()
    files, manifest = compute(work_dir, ids_path)
    root.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        _write_atomic(guard_target(root / name), data)
    manifest["v1_sha256_before"] = before
    manifest["v1_sha256_after"] = check_v1_unchanged(before)
    manifest["git_head"] = _git("rev-parse", "HEAD")
    write_manifest(manifest)
    for v in VARIANTS:
        info = manifest["variants"][v]
        out(f"{info['file']}: {info['rows']} chunks from {info['documents']} documents")
    out(f"Wrote {root}")
    return manifest


def _sqlite_index_check(db: Path, collection: str) -> dict[str, Any]:
    """Count, dimension and persisted embedding-function name of a Chroma collection (read-only sqlite)."""
    con = sqlite3.connect(f"file:{(db / 'chroma.sqlite3').as_posix()}?mode=ro", uri=True)
    try:
        row = con.execute("select id, dimension, config_json_str from collections where name = ?",
                          (collection,)).fetchone()
        if row is None:
            raise BuildError(f"{db}: no collection {collection!r}")
        cid, dim, cfg = row
        count = con.execute("select count(*) from embeddings e join segments s on e.segment_id = s.id "
                            "where s.collection = ?", (cid,)).fetchone()[0]
    finally:
        con.close()
    ef = (json.loads(cfg or "{}").get("embedding_function") or {})
    return {"count": count, "dimension": dim, "embedding_function": ef.get("name")}


def verify(work_dir: Path, ids_path: Path = IDS_PATH, out: Callable[[str], None] = print) -> dict[str, Any]:
    """Read-only. Rebuild the files in memory and compare them with disk and the manifest."""
    manifest = read_manifest()
    files, fresh = compute(work_dir, ids_path)
    problems = []
    for key in ("selection_ids", "source_text_sha256", "cleaner_source_sha256", "documents", "fallbacks"):
        if manifest.get(key) != fresh.get(key):
            problems.append(f"manifest {key} differs from a fresh build")
    for name, data in files.items():
        path = v2_root() / name
        if not path.is_file():
            problems.append(f"{name}: missing")
        elif sha256_file(path) != sha256_bytes(data):
            problems.append(f"{name}: on-disk SHA-256 differs from a fresh build")
    for v in VARIANTS:
        if manifest["variants"].get(v) != fresh["variants"][v]:
            problems.append(f"manifest variant {v} differs from a fresh build")
    if manifest["judgments"] != fresh["judgments"]:
        problems.append("manifest judgments entry differs from a fresh build")
    now = v1_hashes()
    if not (manifest.get("v1_sha256_before") == manifest.get("v1_sha256_after") == now):
        problems.append("v1 SHA-256 now differs from the manifest")
    for key, info in manifest.get("indexes", {}).items():
        try:
            got = _sqlite_index_check(Path(config.DATA_DIR / info["path"]), info["collection"])
        except (BuildError, sqlite3.Error) as exc:
            problems.append(f"index {key}: {exc}")
            continue
        for field in ("count", "dimension", "embedding_function"):
            if got[field] != info[field]:
                problems.append(f"index {key}: {field} {got[field]!r} != manifest {info[field]!r}")
    if problems:
        raise BuildError("verify failed:\n  " + "\n  ".join(problems))
    report = {"files": {n: sha256_bytes(d) for n, d in files.items()}, "v1_sha256": now,
              "indexes": sorted(manifest.get("indexes", {}))}
    out("verify: OK (files match a fresh build and the manifest; v1 unchanged)")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--work-dir", type=Path, default=sc_source.DEFAULT_WORK_DIR)
    parser.add_argument("--ids", type=Path, default=IDS_PATH)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("chunks", help="write both chunk files, judgments.jsonl and MANIFEST.json once")
    sub.add_parser("verify", help="read-only check against a fresh in-memory build and the manifest")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    work_dir = args.work_dir.expanduser()
    try:
        if args.command == "chunks":
            build_chunks(work_dir, args.ids)
        else:
            verify(work_dir, args.ids)
    except BuildError as exc:
        print(f"STOP: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
