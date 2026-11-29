"""Embed a corpus v2 chunk file with BGE-M3 on Colab (self-contained: no repository imports).

Reads chunks.jsonl or chunks_headnote.jsonl (one JSON record per chunk with
chunk_id and text), checks its SHA-256 against the value in MANIFEST.json,
times EXACTLY the first 100 chunks and prints chunks/second, then embeds every
chunk and writes, without overwriting anything:

    bge_vectors_<variant>.npy     float32, rows in chunk-file order, 1024 columns
    bge_chunk_ids_<variant>.json  the chunk_ids in the same order
    bge_meta_<variant>.json       input SHA-256, rows, dimension, model and revision,
                                  library versions, device, dtype, timing, output SHA-256s

Encoding matches backend/embeddings.py BGEM3EmbeddingFunction exactly:
SentenceTransformer("BAAI/bge-m3").encode(texts, batch_size=32,
show_progress_bar=False, convert_to_numpy=True), float32, no normalisation.
Import locally with: python backend/corpus/build_v2.py import-bge ...

Colab cells (Runtime > Change runtime type > T4 GPU):

  # 1. install (torch with CUDA is preinstalled; pin the local sentence-transformers version)
  !pip install -q "sentence-transformers==6.3.0"
  !nvidia-smi --query-gpu=name,memory.total --format=csv

  # 2. upload colab_embed_bge_v2.py, chunks.jsonl and chunks_headnote.jsonl
  from google.colab import files
  uploaded = files.upload()

  # 3. run, one variant at a time (SHA-256 values from MANIFEST.json "variants")
  !python colab_embed_bge_v2.py --chunks chunks.jsonl --variant exclude --sha256 <exclude sha256> --out out
  !python colab_embed_bge_v2.py --chunks chunks_headnote.jsonl --variant include --sha256 <include sha256> --out out

  # 4. download
  !cd out && zip -q ../bge_v2_vectors.zip bge_* && cd .. && ls -l bge_v2_vectors.zip
  files.download("bge_v2_vectors.zip")
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

MODEL_NAME = "BAAI/bge-m3"
BATCH_SIZE = 32
TIMING_CHUNKS = 100


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def load_chunks(path: Path) -> tuple[list[str], list[str]]:
    ids, texts = [], []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            record = json.loads(line)
            ids.append(record["chunk_id"])
            texts.append(record["text"])
    if not ids or len(ids) != len(set(ids)):
        raise SystemExit(f"{path}: empty or duplicate chunk_id")
    return ids, texts


def _sync() -> None:
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.synchronize()
    except ImportError:
        pass


def encode(model: Any, texts: list[str]) -> Any:
    import numpy as np

    return np.asarray(model.encode(texts, batch_size=BATCH_SIZE, show_progress_bar=False, convert_to_numpy=True),
                      dtype=np.float32)


def _versions() -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for module in ("sentence_transformers", "torch", "numpy"):
        try:
            out[module] = __import__(module).__version__
        except ImportError:
            out[module] = None
    return out


def _device() -> str:
    try:
        import torch

        return torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu"
    except ImportError:
        return "cpu"


def _revision(model_name: str) -> str | None:
    try:
        from huggingface_hub import HfApi

        return HfApi().model_info(model_name).sha
    except Exception:  # offline or not on the Hub: recorded as unknown
        return None


def run(chunks: Path, expected_sha256: str, variant: str, out_dir: Path, model: Any | None = None,
        model_name: str = MODEL_NAME, log: Any = print) -> dict[str, Any]:
    import numpy as np

    targets = {k: out_dir / f"bge_{k}_{variant}.{ext}" for k, ext in
               (("vectors", "npy"), ("chunk_ids", "json"), ("meta", "json"))}
    existing = [str(p) for p in targets.values() if p.exists()]
    if existing:
        raise SystemExit(f"refusing to overwrite {existing}")
    actual = sha256_file(chunks)
    if actual != expected_sha256:
        raise SystemExit(f"{chunks.name}: SHA-256 {actual} != expected {expected_sha256}")
    ids, texts = load_chunks(chunks)
    loaded_here = model is None
    if model is None:
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer(model_name)  # float32 by default
    n_time = min(TIMING_CHUNKS, len(texts))
    _sync()
    t0 = time.perf_counter()
    encode(model, texts[:n_time])
    _sync()
    seconds = time.perf_counter() - t0
    rate = n_time / seconds if seconds > 0 else float("inf")
    log(f"timing: {n_time} chunks in {seconds:.2f} s = {rate:.1f} chunks/second; "
        f"expected total about {len(texts) / rate / 60:.1f} min")
    t1 = time.perf_counter()
    vectors = encode(model, texts)
    _sync()
    total = time.perf_counter() - t1
    if vectors.shape[0] != len(ids):
        raise SystemExit(f"got {vectors.shape[0]} vectors for {len(ids)} chunks")
    out_dir.mkdir(parents=True, exist_ok=True)
    np.save(targets["vectors"], np.ascontiguousarray(vectors), allow_pickle=False)
    targets["chunk_ids"].write_bytes((json.dumps(ids) + "\n").encode("utf-8"))
    meta = {
        "variant": variant, "input_file": chunks.name, "input_sha256": actual, "rows": len(ids),
        "dimension": int(vectors.shape[1]), "model": model_name,
        "model_revision": _revision(model_name) if loaded_here else None,
        **_versions(), "device": _device(), "dtype": "float32", "normalize_embeddings": False,
        "batch_size": BATCH_SIZE,
        "timing": {"chunks": n_time, "seconds": round(seconds, 3), "chunks_per_second": round(rate, 2)},
        "total_seconds": round(total, 1),
        "vectors_sha256": sha256_file(targets["vectors"]), "ids_sha256": sha256_file(targets["chunk_ids"]),
    }
    targets["meta"].write_bytes((json.dumps(meta, indent=1, sort_keys=True) + "\n").encode("utf-8"))
    log(f"wrote {len(ids)} x {meta['dimension']} vectors in {total:.0f} s to {out_dir}")
    return meta


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--chunks", type=Path, required=True)
    parser.add_argument("--variant", choices=("exclude", "include"), required=True)
    parser.add_argument("--sha256", required=True, help="expected SHA-256 of the chunk file (MANIFEST.json)")
    parser.add_argument("--out", type=Path, default=Path("out"))
    args = parser.parse_args(argv)
    run(args.chunks, args.sha256, args.variant, args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
