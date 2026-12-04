"""Shared Gemini access through the answer cache (answer_cache.py, ANSWER_CACHE in config.py).

Every Gemini feature goes through here: /ask (qa.py, via cached_generate with its own request
function) and the document features in documents.py (via generate_text). The cache key is
SHA-256 of model + exact prompt, entries live in backend/cache/answers/ (gitignored), and the
mode is ANSWER_CACHE (read_write default, read_only, off) unless overridden per call with
use_answer_cache(). A hit makes no Gemini call; a miss calls Gemini and, in read_write, saves a
non-empty answer. When Gemini fails and nothing is cached the caller gets a 503 with
ANSWER_SERVICE_UNAVAILABLE.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
from types import SimpleNamespace
from typing import Any

from fastapi import HTTPException

import answer_cache
import ratelimit
import config

MODEL_NAME = "gemini-3.6-flash"
ANSWER_SERVICE_UNAVAILABLE = "The answer service is busy or out of quota; try again later."
RETRY_ATTEMPTS = 2
RETRY_PAUSE_SECONDS = 2.0

# Per-call ANSWER_CACHE override (use_answer_cache / qa.ask_question(answer_cache=...)).
_answer_cache_override: ContextVar[str | None] = ContextVar("answer_cache_override", default=None)


class AnswerServiceUnavailable(HTTPException):
    """The user-facing 503 when Gemini fails and no cached answer exists. Marked as a wrapper so
    answer_cache.is_quota_error() judges the underlying error, not this message."""

    is_wrapper = True

    def __init__(self) -> None:
        super().__init__(status_code=503, detail=ANSWER_SERVICE_UNAVAILABLE)


def answer_cache_mode() -> str:
    return _answer_cache_override.get() or config.SETTINGS.answer_cache


@contextmanager
def use_answer_cache(mode: str | None) -> Iterator[None]:
    """Override ANSWER_CACHE for the calls inside the block (None keeps the setting)."""
    if mode is not None and mode not in config.VALID_ANSWER_CACHE:
        raise ValueError(f"answer_cache must be one of {', '.join(config.VALID_ANSWER_CACHE)}")
    token = _answer_cache_override.set(mode)
    try:
        yield
    finally:
        _answer_cache_override.reset(token)


def cache_key(prompt: str, model: str = MODEL_NAME) -> str:
    return answer_cache.cache_key(model, prompt)


def is_cached(prompt: str, model: str = MODEL_NAME) -> bool:
    """Whether a prompt has a cached answer (no Gemini call); used by the warm scripts."""
    return answer_cache.read_cached_entry(cache_key(prompt, model), answer_cache.APP_CACHE_DIR) is not None


def cached_generate(prompt: str, generate: Callable[[str], Any], model: str = MODEL_NAME):
    """The cache layer: a cached answer as SimpleNamespace(text, answer_source="cache", cached_at),
    otherwise ``generate(prompt)`` (saved in read_write when its .text is non-empty)."""
    mode = answer_cache_mode()
    if mode == "off":
        ratelimit.charge_gemini_call()
        return generate(prompt)
    key = answer_cache.cache_key(model, prompt)
    entry = answer_cache.read_cached_entry(key, answer_cache.APP_CACHE_DIR)
    if entry is not None:
        return SimpleNamespace(text=entry["answer"], answer_source="cache", cached_at=entry["cached_at"])
    # Only a request that reaches Gemini counts toward the signed-in user's daily cap (ratelimit.py);
    # saved answers above never do.
    ratelimit.charge_gemini_call()
    response = generate(prompt)
    text = getattr(response, "text", None)
    if mode == "read_write" and isinstance(text, str) and text.strip():
        try:
            answer_cache.write_cached_answer(key, model, text, answer_cache.APP_CACHE_DIR)
        except OSError as error:  # a cache write failure must never fail the answer
            print(f"WARNING: could not save Gemini answer to cache: {error}")
    return response


# --- document features ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GeneratedText:
    """Generated text and where it came from ("gemini" or "cache"; cached_at only for cache)."""

    text: str
    answer_source: str
    cached_at: str | None = None

    def marker(self) -> dict[str, str]:
        """The response fields the UI uses for its "From cache" note."""
        fields = {"answer_source": self.answer_source}
        if self.cached_at:
            fields["cached_at"] = self.cached_at
        return fields


@lru_cache(maxsize=1)
def _client():
    from google import genai  # imported lazily so tests never build a client

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not found. Add it to backend/.env as GEMINI_API_KEY=your_key_here")
    return genai.Client(api_key=api_key)


def request(prompt: str):
    """One Gemini request with the document features' settings (default generation config)."""
    return _client().models.generate_content(model=MODEL_NAME, contents=prompt)


def _request_with_retry(prompt: str):
    """Two attempts, 2 s apart; an empty answer counts as a failure. Raises the 503 wrapper."""
    last_error: BaseException | None = None
    for attempt in range(RETRY_ATTEMPTS):
        try:
            response = request(prompt)
            if (getattr(response, "text", None) or "").strip():
                return response
            last_error = RuntimeError("Gemini returned an empty answer")
        except Exception as error:
            print(f"DEBUG Gemini error (attempt {attempt}): {type(error).__name__}: {error}")
            last_error = error
        if attempt + 1 < RETRY_ATTEMPTS:
            time.sleep(RETRY_PAUSE_SECONDS)
    raise AnswerServiceUnavailable() from last_error


def generate_text(prompt: str) -> GeneratedText:
    """Generated text for a document-feature prompt, through the answer cache."""
    response = cached_generate(prompt, _request_with_retry)
    return GeneratedText(
        text=(getattr(response, "text", None) or "").strip(),
        answer_source=getattr(response, "answer_source", "gemini"),
        cached_at=getattr(response, "cached_at", None),
    )
