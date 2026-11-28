"""Reading corpus v2 chunk files (one JSON record per chunk) for the retrievers.

Kept free of heavy imports: bm25_search imports it at query time.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

CHUNK_FIELDS = (
    "bns_sections", "case_name", "chunk_id", "chunk_index", "citation", "cleaning", "court", "decision_date",
    "doc_id", "groups", "headnote", "ipc_sections", "n_chunks", "text", "tier", "title", "type", "year",
)


def chroma_metadata(record: dict[str, Any]) -> dict[str, str | int]:
    """Scalar-only metadata, with the keys the v1 retrievers already read (case_name, court, year,
    ipc_sections as a JSON string, chunk_index) plus the v2 fields."""
    return {
        "case_name": record["case_name"], "court": record["court"], "year": int(record["year"]),
        "ipc_sections": json.dumps(record["ipc_sections"]), "chunk_index": int(record["chunk_index"]),
        "chunk_id": record["chunk_id"], "doc_id": record["doc_id"], "title": record["title"],
        "citation": record["citation"], "decision_date": record["decision_date"] or "",
        "type": record["type"], "tier": record["tier"], "groups": ";".join(record["groups"]),
        "bns_sections": json.dumps(record["bns_sections"]), "headnote": record["headnote"],
        "cleaning": record["cleaning"], "n_chunks": int(record["n_chunks"]),
    }


def read_chunks(path: Path) -> list[dict[str, Any]]:
    """All chunk records of a v2 chunk file, in file order; fails on a malformed record."""
    records = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        record = json.loads(line)
        missing = [f for f in CHUNK_FIELDS if f not in record]
        if missing:
            raise ValueError(f"{path.name} line {line_number}: missing fields {missing}")
        records.append(record)
    if not records:
        raise ValueError(f"no chunks in {path}")
    ids = [r["chunk_id"] for r in records]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path.name}: duplicate chunk_id")
    return records


def chunk_records(path: Path) -> tuple[list[str], list[str], list[dict[str, str | int]]]:
    """(ids, documents, metadatas) in file order, the shape build_chunk_records returns for v1."""
    records = read_chunks(path)
    return [r["chunk_id"] for r in records], [r["text"] for r in records], [chroma_metadata(r) for r in records]
