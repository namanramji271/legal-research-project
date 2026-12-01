"""Disk cache of Gemini answers, keyed by model + exact prompt, and Gemini error helpers.

Used by /ask (qa.py, ANSWER_CACHE in config.py) with entries in backend/cache/answers/,
and by the QA eval scripts through eval/qa_cache.py with entries in backend/eval/cache/.
Both folders are gitignored.

The key is SHA-256 of the model name concatenated with the exact prompt. Keep this
formula unchanged: existing cache entries are only reusable if it is. Because the
prompt holds the question, the conversation history, the persona instructions and the
full retrieved context, a changed question, history, retrieval or corpus is a miss.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

APP_CACHE_DIR = Path(__file__).resolve().parent / "cache" / "answers"

_QUOTA_MARKERS = ("429", "quota", "resource_exhausted", "rate limit")


def cache_key(model_name: str, prompt: str) -> str:
    return hashlib.sha256(f"{model_name}{prompt}".encode("utf-8")).hexdigest()


def cache_path(key: str, cache_dir: Path = APP_CACHE_DIR) -> Path:
    return cache_dir / f"{key}.json"


def read_cached_entry(key: str, cache_dir: Path = APP_CACHE_DIR) -> dict[str, str] | None:
    """{"answer", "cached_at"} for a cached key, or None if missing or unreadable.

    cached_at is the ISO-8601 UTC time the answer was saved; entries written before it was
    recorded (the eval cache) fall back to the file's modification time."""
    path = cache_path(key, cache_dir)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        answer = str(data["answer"])
        cached_at = data.get("cached_at")
        if not isinstance(cached_at, str) or not cached_at:
            cached_at = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat(timespec="seconds")
    except (OSError, json.JSONDecodeError, KeyError, TypeError, AttributeError):
        return None
    return {"answer": answer, "cached_at": cached_at}


def read_cached_answer(key: str, cache_dir: Path = APP_CACHE_DIR) -> str | None:
    """Return the cached answer text, or None if missing or unreadable."""
    entry = read_cached_entry(key, cache_dir)
    return None if entry is None else entry["answer"]


def write_cached_answer(
    key: str,
    model_name: str,
    answer: str,
    cache_dir: Path = APP_CACHE_DIR,
    cached_at: str | None = None,
) -> None:
    """Write atomically so a stop mid-write never leaves a broken entry."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_path(key, cache_dir)
    temporary_path = path.with_suffix(".tmp")
    entry = {
        "model": model_name,
        "prompt_sha256": key,
        "answer": answer,
        "cached_at": cached_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    temporary_path.write_text(json.dumps(entry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary_path.replace(path)


def _error_chain(error: BaseException) -> list[BaseException]:
    chain: list[BaseException] = []
    pending: BaseException | None = error
    seen: set[int] = set()
    while pending is not None and id(pending) not in seen:
        seen.add(id(pending))
        chain.append(pending)
        pending = pending.__cause__ or pending.__context__
    return chain


def is_quota_error(error: BaseException) -> bool:
    """True if any exception in the cause chain looks like a 429 / quota error.

    Exceptions marked ``is_wrapper`` (qa.py's user-facing 503, whose message mentions quota
    for every failure) are skipped; their cause decides."""
    for pending in _error_chain(error):
        if getattr(pending, "is_wrapper", False):
            continue
        status = getattr(pending, "status_code", None) or getattr(pending, "code", None)
        message = f"{pending} {getattr(pending, 'detail', '')}".lower()
        if status == 429 or any(marker in message for marker in _QUOTA_MARKERS):
            return True
    return False


def describe_error(error: BaseException) -> dict[str, Any]:
    """Describe the root exception, not qa.py's generic 503 wrapper."""
    root = _error_chain(error)[-1]
    status = getattr(root, "status_code", None) or getattr(root, "code", None)
    return {
        "type": type(root).__name__,
        "status": status if isinstance(status, (int, str)) else None,
        "message": str(root),
        "quota": is_quota_error(error),
    }
