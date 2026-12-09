"""The answer cache around every LLM call (answer_cache.py, ANSWER_CACHE in config.py).

The module keeps its historical name; the model is called through llm.py (LLM_PROVIDER:
openrouter or gemini), never through a provider SDK here. Every generating feature goes through
here: /ask (qa.py, via cached_generate with its own request function) and the document features in
documents.py (via generate_text). The cache key is SHA-256 of the active model + exact prompt
(llm.model(); the eval caches and the landing showcase stay keyed by MODEL_NAME, the pinned
Gemini model), entries live in backend/cache/answers/ (gitignored), and the
mode is ANSWER_CACHE (read_write default, read_only, off) unless overridden per call with
use_answer_cache(). A hit makes no Gemini call; a miss calls Gemini and, in read_write, saves a
non-empty answer. When Gemini fails and nothing is cached the caller gets a 503 with
ANSWER_SERVICE_UNAVAILABLE.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

from fastapi import HTTPException

import answer_cache
import config
import llm
import ratelimit

# The pinned Gemini model: the eval caches (paper numbers) and the landing showcase are keyed by it.
# The app cache follows the active provider's model (llm.model()).
MODEL_NAME = llm.GEMINI_MODEL
ANSWER_SERVICE_UNAVAILABLE = llm.ANSWER_SERVICE_UNAVAILABLE

# Per-call ANSWER_CACHE override (use_answer_cache / qa.ask_question(answer_cache=...)).
_answer_cache_override: ContextVar[str | None] = ContextVar("answer_cache_override", default=None)


# The user-facing 503 (llm.py), importable from here and from qa as before.
AnswerServiceUnavailable = llm.AnswerServiceUnavailable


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


def cache_key(prompt: str, model: str | None = None) -> str:
    """Cache key for a prompt under a model (default: the active provider's model)."""
    return answer_cache.cache_key(model or llm.model(), prompt)


def is_cached(prompt: str, model: str | None = None) -> bool:
    """Whether a prompt has a cached answer (no model call); used by the warm scripts."""
    return answer_cache.read_cached_entry(cache_key(prompt, model), answer_cache.APP_CACHE_DIR) is not None


def cached_generate(prompt: str, generate: Callable[[str], Any], model: str | None = None):
    """The cache layer: a cached answer as SimpleNamespace(text, answer_source="cache", cached_at),
    otherwise ``generate(prompt)`` (saved in read_write when its .text is non-empty)."""
    mode = answer_cache_mode()
    model = model or llm.model()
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
    """Generated text and where it came from. answer_source is "gemini" for any live answer (the
    frontend only tells "cache" apart) or "cache" (with cached_at); answered_by is
    "provider:model" for a live answer."""

    text: str
    answer_source: str
    cached_at: str | None = None
    answered_by: str | None = None

    def marker(self) -> dict[str, str]:
        """The response fields the UI uses for its "From cache" note, plus answered_by."""
        fields = {"answer_source": self.answer_source}
        if self.cached_at:
            fields["cached_at"] = self.cached_at
        if self.answered_by:
            fields["answered_by"] = self.answered_by
        return fields


def request(prompt: str):
    """One request with the document features' settings (provider default temperature), through
    llm.py. Module-level so the warm script and tests can replace or wrap it."""
    return llm.request(prompt)


def _request_with_retry(prompt: str):
    """Two attempts, 2 s apart (llm.generate); an empty answer counts as a failure. Raises the 503."""
    return llm.generate(prompt, retry_empty=True, send=lambda sent: request(sent))


def generate_text(prompt: str) -> GeneratedText:
    """Generated text for a document-feature prompt, through the answer cache."""
    response = cached_generate(prompt, _request_with_retry)
    return GeneratedText(
        text=(getattr(response, "text", None) or "").strip(),
        answer_source=getattr(response, "answer_source", "gemini"),
        cached_at=getattr(response, "cached_at", None),
        answered_by=getattr(response, "answered_by", None),
    )
