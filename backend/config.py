"""Retrieval and corpus settings read from the environment.

This is the only module that reads RETRIEVER, BM25_MIN_SCORE, CORPUS_VERSION,
CORPUS_HEADNOTE, QUERY_TRANSLATION and ANSWER_CACHE. Other modules import ``SETTINGS`` (or call
``corpus_paths()``) from here instead of calling ``os.environ``.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

VALID_RETRIEVERS = ("bm25", "dense", "hybrid")
DEFAULT_RETRIEVER = "bm25"
DEFAULT_BM25_MIN_SCORE = 0.0
# v1 = frozen ILDC baseline (48 judgments); v2 = Supreme Court PDFs from
# s3://indian-supreme-court-judgments (Dattam Labs, CC-BY-4.0). The app runs on
# v2 by default (gold v2 evaluation: BM25 + stopwords, body only); v1 stays
# selectable with CORPUS_VERSION=v1.
VALID_CORPUS_VERSIONS = ("v1", "v2")
DEFAULT_CORPUS_VERSION = "v2"
# Whether chunks include the SCR headnote (v2 only; v1 has no headnote).
VALID_CORPUS_HEADNOTE = ("exclude", "include")
DEFAULT_CORPUS_HEADNOTE = "exclude"
# BNS -> IPC query translation for retrieval (query_translation.py): on by default.
TRUE_VALUES = ("on", "true", "1", "yes")
FALSE_VALUES = ("off", "false", "0", "no")
DEFAULT_QUERY_TRANSLATION = True
# /ask answer cache (answer_cache.py, backend/cache/answers/): off = always call Gemini, never
# read or write; read_write = serve cached answers, save new ones; read_only = serve, never save.
VALID_ANSWER_CACHE = ("off", "read_write", "read_only")
DEFAULT_ANSWER_CACHE = "read_write"

DATA_DIR = Path(__file__).resolve().parent / "data"


@dataclass(frozen=True)
class Settings:
    """Validated retrieval and corpus settings."""

    retriever: str
    bm25_min_score: float
    corpus_version: str = DEFAULT_CORPUS_VERSION
    corpus_headnote: str = DEFAULT_CORPUS_HEADNOTE
    query_translation: bool = DEFAULT_QUERY_TRANSLATION
    answer_cache: str = DEFAULT_ANSWER_CACHE


def _choice(env: Mapping[str, str], name: str, valid: tuple[str, ...], default: str) -> str:
    value = (env.get(name) or default).strip().lower()
    if value not in valid:
        raise ValueError(f"{name} must be one of {', '.join(valid)}; got {value!r}")
    return value


def load_settings(environ: Mapping[str, str] | None = None) -> Settings:
    """Read and validate settings from ``environ`` (default os.environ)."""
    env = os.environ if environ is None else environ

    retriever = _choice(env, "RETRIEVER", VALID_RETRIEVERS, DEFAULT_RETRIEVER)

    raw_min_score = (env.get("BM25_MIN_SCORE") or "").strip()
    try:
        bm25_min_score = float(raw_min_score) if raw_min_score else DEFAULT_BM25_MIN_SCORE
    except ValueError as error:
        raise ValueError(
            f"BM25_MIN_SCORE must be a number; got {raw_min_score!r}"
        ) from error

    corpus_version = _choice(env, "CORPUS_VERSION", VALID_CORPUS_VERSIONS, DEFAULT_CORPUS_VERSION)
    corpus_headnote = _choice(env, "CORPUS_HEADNOTE", VALID_CORPUS_HEADNOTE, DEFAULT_CORPUS_HEADNOTE)
    if corpus_version == "v1" and corpus_headnote != "exclude":
        raise ValueError("CORPUS_HEADNOTE=include needs CORPUS_VERSION=v2; v1 has no headnotes")

    raw_translation = (env.get("QUERY_TRANSLATION") or "").strip().lower()
    if raw_translation and raw_translation not in TRUE_VALUES + FALSE_VALUES:
        raise ValueError(
            f"QUERY_TRANSLATION must be one of {', '.join(TRUE_VALUES + FALSE_VALUES)}; got {raw_translation!r}"
        )
    query_translation = raw_translation in TRUE_VALUES if raw_translation else DEFAULT_QUERY_TRANSLATION

    answer_cache = _choice(env, "ANSWER_CACHE", VALID_ANSWER_CACHE, DEFAULT_ANSWER_CACHE)

    return Settings(
        retriever=retriever,
        bm25_min_score=bm25_min_score,
        corpus_version=corpus_version,
        corpus_headnote=corpus_headnote,
        query_translation=query_translation,
        answer_cache=answer_cache,
    )


SETTINGS = load_settings()


@dataclass(frozen=True)
class CorpusPaths:
    """Where one corpus version's judgments and indexes live."""

    version: str
    headnote: str
    judgments: Path
    minilm_db: Path
    minilm_collection: str
    bge_db: Path
    bge_collection: str
    # v2 only: one record per chunk (corpus/build_v2.py); None for v1, which chunks judgments.jsonl.
    chunks: Path | None = None


def corpus_paths(version: str | None = None, headnote: str | None = None) -> CorpusPaths:
    """Paths for a corpus version; defaults come from ``SETTINGS``.

    v1 keeps the original locations so existing data and indexes need no move.
    v2 lives under data/corpora/v2/, with separate collections per headnote
    variant so both can be built and compared side by side.
    """
    version = (version or SETTINGS.corpus_version).lower()
    headnote = (headnote or SETTINGS.corpus_headnote).lower()
    if version not in VALID_CORPUS_VERSIONS:
        raise ValueError(f"unknown corpus version {version!r}")
    if headnote not in VALID_CORPUS_HEADNOTE:
        raise ValueError(f"unknown headnote setting {headnote!r}")

    if version == "v1":
        if headnote != "exclude":
            raise ValueError("v1 has no headnotes; use headnote='exclude'")
        return CorpusPaths(
            version="v1",
            headnote="exclude",
            judgments=DATA_DIR / "judgments.jsonl",
            minilm_db=DATA_DIR / "chroma_db",
            minilm_collection="judgment_chunks",
            bge_db=DATA_DIR / "chroma_db_bge",
            bge_collection="judgments_bge_m3",
        )

    root = DATA_DIR / "corpora" / version
    suffix = "_headnote" if headnote == "include" else ""
    return CorpusPaths(
        version=version,
        headnote=headnote,
        judgments=root / "judgments.jsonl",
        minilm_db=root / f"chroma_minilm{suffix}",
        minilm_collection=f"judgment_chunks_{version}{suffix}",
        bge_db=root / f"chroma_bge{suffix}",
        bge_collection=f"judgments_bge_m3_{version}{suffix}",
        chunks=root / f"chunks{suffix}.jsonl",
    )


class CorpusNotBuiltError(RuntimeError):
    """The active corpus's local files are missing; raised at app startup."""


def check_corpus_built(paths: CorpusPaths | None = None) -> None:
    """Fail fast when the v2 files the app opens are missing (they are gitignored, built locally).

    v2 needs its chunk file (BM25), judgments.jsonl (documents.py) and the MiniLM index (the /search
    badge, documents.py and RETRIEVER=dense/hybrid). BGE-M3 is not used by the app. v1 is not checked.
    """
    paths = paths or corpus_paths()
    if paths.version == "v1":
        return
    required = [paths.chunks, paths.judgments, paths.minilm_db]
    missing = [p for p in required if p is None or not p.exists()]
    if not missing:
        return
    variant = paths.headnote
    raise CorpusNotBuiltError(
        f"Corpus {paths.version} (CORPUS_HEADNOTE={variant}) is not built locally. Missing:\n"
        + "".join(f"  - {p}\n" for p in missing)
        + "Build it from the repository root (see README, 'Corpus v2'):\n"
        "  python backend/corpus/build_v2.py chunks\n"
        f"  python backend/corpus/build_v2.py minilm --variant {variant}\n"
        "or run the app on the v1 corpus with CORPUS_VERSION=v1."
    )
