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
outside backend/data/corpora/v2/ or inside a v1 location, and checks v1 before
and after: judgments.jsonl by raw SHA-256, each v1 Chroma index by a content
fingerprint read with sqlite mode=ro (Chroma rewrites its files on a query-only
open, so raw hashes of chroma_db/ and chroma_db_bge/ are recorded for
information only).

Usage (from the repository root):
    python backend/corpus/build_v2.py chunks        # both chunk files, judgments.jsonl, MANIFEST.json
    python backend/corpus/build_v2.py verify        # read-only: rebuilds in memory, compares with disk and manifest
    python backend/corpus/build_v2.py v1-fingerprint  # read-only: v1 content fingerprint and raw hashes (JSON)
    python backend/corpus/build_v2.py minilm --variant exclude|include
    #  Colab: backend/scripts/colab_embed_bge_v2.py (see its docstring for the cells)
    python backend/corpus/build_v2.py import-bge --variant exclude|include \\
        --vectors bge_vectors_<v>.npy --ids-file bge_chunk_ids_<v>.json --meta bge_meta_<v>.json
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


def _v1_key(path: Path) -> str:
    base = config.DATA_DIR
    return path.relative_to(base).as_posix() if path.is_relative_to(base) else path.as_posix()


def v1_files_sha256() -> dict[str, str | None]:
    """Raw SHA-256 of each v1 location (directories as a tree hash). For information only: Chroma rewrites
    chroma.sqlite3 and the HNSW files on a query-only open, so these change without any content change."""
    return {_v1_key(p): _tree_sha256(p) for p in v1_locations()}


QUEUE_ENCODING = "FLOAT32"
QUEUE_DELETE = 3  # chromadb Operation.DELETE
V1_BASELINE_PATH = BACKEND_DIR / "corpus" / "v1_content_baseline.json"


def _cannot(db: Path, why: str) -> BuildError:
    return BuildError(f"cannot fingerprint v1 content: {db.name}: {why}")


def collection_fingerprint(db: Path, collection: str) -> dict[str, Any]:
    """Content fingerprint of one Chroma collection, read with sqlite mode=ro (never a Chroma client).

    The vectors are read from embeddings_queue, taking the latest seq_id per id that carries a vector.
    Raises "cannot fingerprint v1 content" when that is not possible: no sqlite file or collection, no
    queue table, fewer queue vectors than embeddings rows, a vector encoding other than FLOAT32, or a
    vector whose length does not match the dimension."""
    sqlite_path = db / "chroma.sqlite3"
    if not sqlite_path.is_file():
        raise _cannot(db, "no chroma.sqlite3")
    con = sqlite3.connect(f"file:{sqlite_path.as_posix()}?mode=ro", uri=True)
    try:
        row = con.execute("select id, dimension, config_json_str, schema_str from collections where name = ?",
                          (collection,)).fetchone()
        if row is None:
            raise _cannot(db, f"no collection {collection!r}")
        cid, dim, cfg, schema = row
        rows = con.execute("select e.id, e.embedding_id from embeddings e join segments s on e.segment_id = s.id "
                           "where s.collection = ?", (cid,)).fetchall()
        meta = con.execute("select e.embedding_id, m.key, m.string_value, m.int_value, m.float_value, m.bool_value "
                           "from embedding_metadata m join embeddings e on m.id = e.id "
                           "join segments s on e.segment_id = s.id where s.collection = ?", (cid,)).fetchall()
        queue = con.execute("select seq_id, operation, encoding, id, vector, topic from embeddings_queue "
                            "order by seq_id").fetchall()
    except sqlite3.Error as exc:
        raise _cannot(db, str(exc)) from exc
    finally:
        con.close()
    queue = [q for q in queue if q[5].rsplit("/", 1)[-1] == cid]
    ops: Counter = Counter()
    vectors: dict[str, bytes] = {}
    for _seq, op, encoding, emb_id, vector, _topic in queue:
        ops[(op, encoding)] += 1
        if op == QUEUE_DELETE:
            vectors.pop(emb_id, None)
        elif vector is not None:
            if encoding != QUEUE_ENCODING:
                raise _cannot(db, f"queue vector encoding {encoding!r} is not {QUEUE_ENCODING}")
            vectors[emb_id] = vector
    ids = sorted(emb_id for _rowid, emb_id in rows)
    covered = [i for i in ids if i in vectors]
    if len(covered) < len(ids):
        raise _cannot(db, f"{len(covered)} queue vectors for {len(ids)} embeddings rows")
    if any(len(vectors[i]) != 4 * dim for i in ids):
        raise _cannot(db, f"a queue vector is not {dim} float32 values")
    meta_lines = [json.dumps(list(m), ensure_ascii=False) for m in sorted(meta, key=lambda m: (m[0], m[1]))]
    names = _known_embedding_functions(json.loads(cfg or "{}")) | _known_embedding_functions(json.loads(schema or "{}"))
    return {
        "collection": collection, "dimension": dim, "embedding_function": ";".join(sorted(names)) or None,
        "embeddings_rows": len(ids), "queue_rows": len(queue),
        "queue_ops": [[op, enc, n] for (op, enc), n in sorted(ops.items(), key=lambda kv: (kv[0][0], str(kv[0][1])))],
        "ids_sha256": sha256_bytes("\n".join(ids).encode("utf-8")),
        "id_vector_sha256": sha256_bytes(b"".join(i.encode("utf-8") + b"\0" + vectors[i] for i in ids)),
        "documents_metadata_sha256": sha256_bytes("\n".join(meta_lines).encode("utf-8")),
    }


def v1_fingerprint() -> dict[str, Any]:
    """judgments.jsonl as a raw file SHA-256; each v1 Chroma index as a content fingerprint. None if missing."""
    p = config.corpus_paths("v1")
    found: dict[str, Any] = {_v1_key(p.judgments): {"sha256": sha256_file(p.judgments)}
                             if p.judgments.is_file() else None}
    for db, name in ((p.minilm_db, p.minilm_collection), (p.bge_db, p.bge_collection)):
        found[_v1_key(db)] = collection_fingerprint(db, name) if db.exists() else None
    return found


def v1_baseline() -> dict[str, Any]:
    """Read-only: the v1 content fingerprint with the raw hashes it was taken against."""
    return {"v1_files_sha256": v1_files_sha256(), "v1_content": v1_fingerprint()}


def check_v1_unchanged(before: dict[str, Any]) -> dict[str, Any]:
    after = v1_fingerprint()
    if after != before:
        changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
        raise BuildError(f"v1 content changed during the build: {changed}")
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
    before = v1_fingerprint()
    files, manifest = compute(work_dir, ids_path)
    root.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        _write_atomic(guard_target(root / name), data)
    manifest["v1_content_before"] = before
    manifest["v1_content_after"] = check_v1_unchanged(before)
    manifest["v1_files_sha256"] = v1_files_sha256()  # information only
    manifest["git_head"] = _git("rev-parse", "HEAD")
    write_manifest(manifest)
    for v in VARIANTS:
        info = manifest["variants"][v]
        out(f"{info['file']}: {info['rows']} chunks from {info['documents']} documents")
    out(f"Wrote {root}")
    return manifest


def _known_embedding_functions(obj: Any) -> set[str]:
    """Names of every 'known' embedding function in a Chroma schema/config JSON object."""
    found: set[str] = set()
    if isinstance(obj, dict):
        ef = obj.get("embedding_function")
        if isinstance(ef, dict) and ef.get("type") == "known" and ef.get("name"):
            found.add(ef["name"])
        for value in obj.values():
            found |= _known_embedding_functions(value)
    elif isinstance(obj, list):
        for value in obj:
            found |= _known_embedding_functions(value)
    return found


def _sqlite_index_check(db: Path, collection: str) -> dict[str, Any]:
    """Count, dimension and persisted embedding-function name of a Chroma collection (read-only sqlite).

    chromadb 1.5 persists the function in collections.schema_str (config_json_str stays empty)."""
    con = sqlite3.connect(f"file:{(db / 'chroma.sqlite3').as_posix()}?mode=ro", uri=True)
    try:
        row = con.execute("select id, dimension, config_json_str, schema_str from collections where name = ?",
                          (collection,)).fetchone()
        if row is None:
            raise BuildError(f"{db}: no collection {collection!r}")
        cid, dim, cfg, schema = row
        count = con.execute("select count(*) from embeddings e join segments s on e.segment_id = s.id "
                            "where s.collection = ?", (cid,)).fetchone()[0]
    finally:
        con.close()
    names = _known_embedding_functions(json.loads(cfg or "{}")) | _known_embedding_functions(json.loads(schema or "{}"))
    return {"count": count, "dimension": dim, "embedding_function": ";".join(sorted(names)) or None}


# --- dense indexes -------------------------------------------------------------------------

SELF_QUERY_POSITIONS = (0.0, 0.5, 1.0)  # first, middle and last chunk
ADD_BATCH = 64
GET_PAGE = 500
BGE_DIMENSION = 1024
SPOT_CHECK_MIN_COSINE = 0.999


def _chunk_file_checked(variant: str, manifest: dict[str, Any]) -> tuple[Path, list[dict[str, Any]]]:
    path = config.corpus_paths("v2", variant).chunks
    if not path.is_file():
        raise BuildError(f"{path} not found: run `build_v2.py chunks` first")
    if sha256_file(path) != manifest["variants"][variant]["sha256"]:
        raise BuildError(f"{path.name}: SHA-256 differs from MANIFEST.json")
    return path, read_chunks(path)


def _positions(n: int) -> list[int]:
    return sorted({round(p * (n - 1)) for p in SELF_QUERY_POSITIONS})


def vectors_in_order(collection: Any, ids: list[str]) -> Any:
    """Stored embeddings as a float32 array in ``ids`` order (Chroma's get(ids=...) does not keep order)."""
    import numpy as np

    by_id: dict[str, Any] = {}
    for start in range(0, len(ids), GET_PAGE):
        got = collection.get(ids=ids[start:start + GET_PAGE], include=["embeddings"])
        by_id.update(zip(got["ids"], got["embeddings"]))
    missing = [i for i in ids if i not in by_id]
    if missing:
        raise BuildError(f"{len(missing)} ids have no stored vector")
    return np.asarray([by_id[i] for i in ids], dtype=np.float32)


STORED_VECTOR_ATOL = 1e-5  # Chroma returns stored float32 vectors with small rounding noise


def embed_in_batches(ef: Any, documents: list[str]) -> Any:
    import numpy as np

    rows = []
    for start in range(0, len(documents), ADD_BATCH):
        rows += [np.asarray(v, dtype=np.float32) for v in ef(documents[start:start + ADD_BATCH])]
    return np.ascontiguousarray(np.stack(rows), dtype=np.float32)


def reopen_checks(db: Path, name: str, ids: list[str], documents: list[str], expected_ef: str,
                  vectors: Any, query_by_vector: bool = False) -> dict[str, Any]:
    """The four reopen checks, plus a check that the stored vectors equal the added ones.

    1. count equals the chunk-file rows; 2. the persisted embedding function is ``expected_ef``
    (collection configuration after reopening without passing one, and the sqlite schema);
    3. stored id order equals the chunk-file order; 4. a chunk's own text (BGE: its own vector)
    returns that chunk first, for the first, middle and last chunk. The vector SHA-256 is taken
    over the exact float32 vectors that were added (``vectors``); Chroma's read-back is compared
    to them within STORED_VECTOR_ATOL, because it is not bit-exact.
    """
    import chromadb
    import numpy as np

    client = chromadb.PersistentClient(path=str(db))
    collection = client.get_collection(name)  # no function passed: the persisted one must come back
    checks: dict[str, Any] = {}
    count = collection.count()
    checks["count"] = {"ok": count == len(ids), "got": count, "expected": len(ids)}
    persisted = (collection.configuration or {}).get("embedding_function")
    persisted_name = persisted.name() if persisted is not None else None
    sqlite_name = _sqlite_index_check(db, name)["embedding_function"]
    checks["embedding_function"] = {"ok": persisted_name == expected_ef and sqlite_name == expected_ef,
                                    "configuration": persisted_name, "sqlite": sqlite_name, "expected": expected_ef}
    stored = []
    for offset in range(0, count, GET_PAGE):
        stored += collection.get(include=[], limit=GET_PAGE, offset=offset)["ids"]
    checks["id_order"] = {"ok": stored == ids, "first_mismatch": next(
        (i for i, (a, b) in enumerate(zip(stored, ids)) if a != b), None if len(stored) == len(ids) else min(
            len(stored), len(ids)))}
    self_query = []
    for i in _positions(len(ids)):
        if query_by_vector:
            got = collection.query(query_embeddings=[vectors[i].tolist()], n_results=1, include=["documents"])
        else:
            got = collection.query(query_texts=[documents[i]], n_results=1, include=["documents"])
        top_id, top_doc = got["ids"][0][0], got["documents"][0][0]
        self_query.append({"chunk_id": ids[i], "top1": top_id, "ok": top_id == ids[i] or top_doc == documents[i]})
    checks["self_query"] = {"ok": all(q["ok"] for q in self_query), "queries": self_query}
    stored = vectors_in_order(collection, ids)
    diff = float(np.abs(stored - vectors).max()) if stored.shape == vectors.shape else None
    checks["stored_vectors"] = {"ok": diff is not None and diff <= STORED_VECTOR_ATOL, "max_abs_diff": diff,
                                "shape": list(stored.shape)}
    del collection, client
    failed = [k for k, v in checks.items() if not v["ok"]]
    if failed:
        raise BuildError(f"reopen checks failed: {failed}: {json.dumps(checks)}")
    return {"checks": checks, "dimension": int(vectors.shape[1]),
            "vector_sha256": sha256_bytes(np.ascontiguousarray(vectors, dtype=np.float32).tobytes())}


def _create_and_fill(db: Path, name: str, model_name: str, ef: Any, ids: list[str], documents: list[str],
                     metadatas: list[dict[str, Any]], embeddings: Any | None = None) -> None:
    import chromadb

    client = chromadb.PersistentClient(path=str(db))
    collection = client.create_collection(name=name, embedding_function=ef,
                                          metadata={"hnsw:space": "cosine", "embedding_model": model_name})
    for start in range(0, len(ids), ADD_BATCH):
        end = start + ADD_BATCH
        kwargs = {"embeddings": embeddings[start:end].tolist()} if embeddings is not None else {}
        collection.add(ids=ids[start:end], documents=documents[start:end], metadatas=metadatas[start:end], **kwargs)
    del collection, client


def _index_targets(kind: str, variant: str) -> tuple[Path, str, str]:
    paths = config.corpus_paths("v2", variant)
    db, name = (paths.minilm_db, paths.minilm_collection) if kind == "minilm" else (paths.bge_db, paths.bge_collection)
    db = guard_target(db)
    if db.exists():
        raise BuildError(f"refusing to overwrite existing index directory {db}")
    return db, name, f"{kind}_{variant}"


def build_minilm(variant: str, ef: Any | None = None, out: Callable[[str], None] = print) -> dict[str, Any]:
    """MiniLM collection for one variant, with the registered JudgmentEmbeddingFunction."""
    from corpus.v2_records import chroma_metadata

    manifest = read_manifest()
    db, name, key = _index_targets("minilm", variant)
    if key in manifest["indexes"]:
        raise BuildError(f"MANIFEST.json already records index {key!r}")
    _path, records = _chunk_file_checked(variant, manifest)
    if ef is None:
        from embeddings import get_embedding_function

        ef = get_embedding_function()
    model_name = getattr(ef, "model_name", "unknown")
    before = v1_fingerprint()
    ids, docs = [r["chunk_id"] for r in records], [r["text"] for r in records]
    vectors = embed_in_batches(ef, docs)  # added explicitly, so their SHA-256 is exact; ef stays for queries
    _create_and_fill(db, name, model_name, ef, ids, docs, [chroma_metadata(r) for r in records], vectors)
    result = reopen_checks(db, name, ids, docs, ef.name(), vectors)
    check_v1_unchanged(before)
    section = {"path": db.relative_to(config.DATA_DIR.resolve()).as_posix(), "collection": name,
               "model": model_name, "embedding_function": ef.name(), "count": len(ids),
               "dimension": result["dimension"], "vector_sha256": result["vector_sha256"],
               "chunks_sha256": manifest["variants"][variant]["sha256"],
               "reopen_checks": {k: v["ok"] for k, v in result["checks"].items()}}
    add_manifest_section(key, section)
    out(f"{key}: {len(ids)} chunks, dim {result['dimension']}, checks "
        f"{section['reopen_checks']}, vector SHA-256 {result['vector_sha256']}")
    return {**section, "checks": result["checks"]}


def check_bge_files(variant: str, vectors_path: Path, ids_path: Path, meta_path: Path,
                    manifest: dict[str, Any], dimension: int = BGE_DIMENSION) -> tuple[Any, list[dict[str, Any]], dict]:
    """Every pre-import check on the Colab output. Raises BuildError before anything is written."""
    import numpy as np

    from embeddings import BGE_MODEL_NAME

    _path, records = _chunk_file_checked(variant, manifest)
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    problems = []
    if meta.get("variant") != variant:
        problems.append(f"meta variant {meta.get('variant')!r} != {variant!r}")
    if meta.get("input_sha256") != manifest["variants"][variant]["sha256"]:
        problems.append("meta input_sha256 differs from the local chunk file")
    if sha256_file(vectors_path) != meta.get("vectors_sha256"):
        problems.append("vectors file SHA-256 differs from the meta file")
    if sha256_file(ids_path) != meta.get("ids_sha256"):
        problems.append("chunk-ids file SHA-256 differs from the meta file")
    if meta.get("model") != BGE_MODEL_NAME:
        problems.append(f"model {meta.get('model')!r} != {BGE_MODEL_NAME!r}")
    if problems:
        raise BuildError("BGE import check failed:\n  " + "\n  ".join(problems))
    vectors = np.load(vectors_path, allow_pickle=False)
    chunk_ids = json.loads(ids_path.read_text(encoding="utf-8"))
    expected_ids = [r["chunk_id"] for r in records]
    if vectors.dtype != np.float32 or vectors.ndim != 2:
        problems.append(f"vectors must be a 2-D float32 array, got {vectors.dtype} with {vectors.ndim} dims")
    elif vectors.shape[0] != len(records):
        problems.append(f"vector count {vectors.shape[0]} != {len(records)} chunks")
    elif vectors.shape[1] != dimension or meta.get("dimension") != dimension:
        problems.append(f"dimension {vectors.shape[1]} (meta {meta.get('dimension')}) != {dimension}")
    if chunk_ids != expected_ids:
        problems.append("chunk_id list differs from the chunk-file order"
                        + (f" (length {len(chunk_ids)} != {len(expected_ids)})" if len(chunk_ids) != len(expected_ids)
                           else f" (first difference at row {next(i for i, (a, b) in enumerate(zip(chunk_ids, expected_ids)) if a != b)})"))
    if not problems:
        if not np.isfinite(vectors).all():
            problems.append("vectors contain NaN or infinity")
        elif (np.linalg.norm(vectors, axis=1) == 0).any():
            problems.append("vectors contain an all-zero row")
    if problems:
        raise BuildError("BGE import check failed:\n  " + "\n  ".join(problems))
    return vectors, records, meta


def import_bge(variant: str, vectors_path: Path, ids_path: Path, meta_path: Path, ef: Any | None = None,
               dimension: int = BGE_DIMENSION, out: Callable[[str], None] = print) -> dict[str, Any]:
    """Load Colab BGE-M3 vectors into Chroma with the registered BGEM3EmbeddingFunction for queries."""
    import numpy as np

    from corpus.v2_records import chroma_metadata

    manifest = read_manifest()
    db, name, key = _index_targets("bge", variant)
    if key in manifest["indexes"]:
        raise BuildError(f"MANIFEST.json already records index {key!r}")
    vectors, records, meta = check_bge_files(variant, vectors_path, ids_path, meta_path, manifest, dimension)
    if ef is None:
        from embeddings import get_bge_embedding_function

        ef = get_bge_embedding_function()
    texts = [r["text"] for r in records]
    spot = []
    for i in _positions(len(records)):  # same model and settings locally as on Colab
        local = np.asarray(ef([texts[i]])[0], dtype=np.float32)
        cos = float(local @ vectors[i] / (np.linalg.norm(local) * np.linalg.norm(vectors[i])))
        spot.append({"chunk_id": records[i]["chunk_id"], "cosine": round(cos, 6)})
    if any(s["cosine"] < SPOT_CHECK_MIN_COSINE for s in spot):
        raise BuildError(f"spot check failed (local vs Colab cosine < {SPOT_CHECK_MIN_COSINE}): {spot}")
    before = v1_fingerprint()
    ids = [r["chunk_id"] for r in records]
    _create_and_fill(db, name, meta["model"], ef, ids, texts, [chroma_metadata(r) for r in records], vectors)
    result = reopen_checks(db, name, ids, texts, ef.name(), vectors, query_by_vector=True)
    check_v1_unchanged(before)
    section = {"path": db.relative_to(config.DATA_DIR.resolve()).as_posix(), "collection": name,
               "model": meta["model"], "embedding_function": ef.name(), "count": len(ids),
               "dimension": result["dimension"], "vector_sha256": result["vector_sha256"],
               "chunks_sha256": manifest["variants"][variant]["sha256"], "spot_check": spot,
               "colab": {k: meta.get(k) for k in ("model_revision", "sentence_transformers", "torch", "device",
                                                  "dtype", "timing", "total_seconds", "vectors_sha256",
                                                  "ids_sha256")},
               "reopen_checks": {k: v["ok"] for k, v in result["checks"].items()}}
    add_manifest_section(key, section)
    out(f"{key}: {len(ids)} vectors imported, checks {section['reopen_checks']}, "
        f"vector SHA-256 {result['vector_sha256']}")
    return section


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
    try:
        now = v1_fingerprint()
    except BuildError as exc:
        problems.append(str(exc))
        now = None
    files_now = v1_files_sha256()
    v1_mode = "content fingerprint" if "v1_content_before" in manifest else "legacy manifest"
    if now is not None:
        problem, v1_mode = _v1_problem(manifest, now, files_now)
        if problem:
            problems.append(problem)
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
    report = {"files": {n: sha256_bytes(d) for n, d in files.items()}, "v1_content": now,
              "v1_files_sha256": files_now, "v1_check": v1_mode, "indexes": sorted(manifest.get("indexes", {}))}
    out(f"verify: OK (files match a fresh build and the manifest; v1 unchanged by {v1_mode})")
    return report


def read_v1_baseline(path: Path | None = None) -> dict[str, Any] | None:
    path = path or V1_BASELINE_PATH
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def _v1_problem(manifest: dict[str, Any], now: dict[str, Any],
                files_now: dict[str, str | None]) -> tuple[str | None, str]:
    """(problem or None, how v1 was checked) for the current v1 state against the manifest.

    A manifest with v1_content_before/after is compared by content. A legacy manifest (raw v1_sha256_* only,
    written before content fingerprints) passes if the raw hashes still match; otherwise the content is
    compared with the pinned baseline, whose raw hashes must equal the manifest's."""
    if "v1_content_before" in manifest:
        ok = manifest["v1_content_before"] == manifest.get("v1_content_after") == now
        return (None if ok else "v1 content now differs from the manifest"), "content fingerprint"
    legacy = manifest.get("v1_sha256_before")
    if legacy is None or legacy != manifest.get("v1_sha256_after"):
        return "manifest records no consistent v1 state", "legacy manifest"
    if files_now == legacy:
        return None, "byte-identical files (legacy manifest)"
    baseline = read_v1_baseline()
    if baseline is None or baseline.get("v1_files_sha256") != legacy:
        return ("v1 raw SHA-256 differs from the legacy manifest and no pinned content baseline "
                f"({V1_BASELINE_PATH.name}) was taken against it"), "legacy manifest"
    if baseline.get("v1_content") != now:
        return "v1 content now differs from the pinned baseline", "pinned content baseline"
    return None, "pinned content baseline"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--work-dir", type=Path, default=sc_source.DEFAULT_WORK_DIR)
    parser.add_argument("--ids", type=Path, default=IDS_PATH)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("chunks", help="write both chunk files, judgments.jsonl and MANIFEST.json once")
    sub.add_parser("verify", help="read-only check against a fresh in-memory build and the manifest")
    sub.add_parser("v1-fingerprint", help="read-only: print the v1 content fingerprint and raw hashes as JSON")
    m = sub.add_parser("minilm", help="build the MiniLM collection for one variant")
    m.add_argument("--variant", choices=VARIANTS, required=True)
    b = sub.add_parser("import-bge", help="import Colab BGE-M3 vectors for one variant")
    b.add_argument("--variant", choices=VARIANTS, required=True)
    b.add_argument("--vectors", type=Path, required=True)
    b.add_argument("--ids-file", type=Path, required=True)
    b.add_argument("--meta", type=Path, required=True)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    work_dir = args.work_dir.expanduser()
    try:
        if args.command == "chunks":
            build_chunks(work_dir, args.ids)
        elif args.command == "verify":
            verify(work_dir, args.ids)
        elif args.command == "v1-fingerprint":
            sys.stdout.write(manifest_bytes(v1_baseline()).decode("ascii"))
        elif args.command == "minilm":
            build_minilm(args.variant)
        else:
            import_bge(args.variant, args.vectors.expanduser(), args.ids_file.expanduser(), args.meta.expanduser())
    except BuildError as exc:
        print(f"STOP: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
