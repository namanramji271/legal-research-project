"""Disk cache and error helpers shared by the QA eval scripts.

The implementation lives in backend/answer_cache.py (shared with /ask). This module keeps
the eval's own cache folder: entries live in backend/eval/cache/<key>.json (gitignored),
where the key is SHA-256 of the model name concatenated with the exact prompt. Keep this
formula unchanged: existing cache entries are only reusable if it is.
"""

from __future__ import annotations

from pathlib import Path

from answer_cache import cache_key, describe_error, is_quota_error  # noqa: F401  (re-exported)
import answer_cache as _shared

CACHE_DIR = Path(__file__).resolve().parent / "cache"


def cache_path(key: str, cache_dir: Path = CACHE_DIR) -> Path:
    return _shared.cache_path(key, cache_dir)


def read_cached_answer(key: str, cache_dir: Path = CACHE_DIR) -> str | None:
    """Return the cached answer text, or None if missing or unreadable."""
    return _shared.read_cached_answer(key, cache_dir)


def write_cached_answer(key: str, model_name: str, answer: str, cache_dir: Path = CACHE_DIR) -> None:
    """Write atomically so a stop mid-write never leaves a broken entry."""
    _shared.write_cached_answer(key, model_name, answer, cache_dir)
