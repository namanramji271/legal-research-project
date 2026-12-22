"""The one way the backend talks to a language model (OpenRouter, Gemini or Switchboard).

No feature imports a provider SDK. qa.py (/ask) and gemini.py (the answer cache and the document
features) call generate() here; the eval scripts call request() with provider="gemini".

Provider: LLM_PROVIDER = "openrouter" (default) | "gemini" | "switchboard".
- openrouter: the openai SDK against https://openrouter.ai/api/v1, key OPENROUTER_API_KEY, model
  OPENROUTER_MODEL, optional comma-separated OPENROUTER_FALLBACK_MODELS (sent as extra_body
  {"models": [...]} so OpenRouter falls back by itself; the model that answered is logged).
- gemini: the google-genai SDK, key GEMINI_API_KEY, model GEMINI_MODEL (pinned; the eval caches
  and the landing showcase are keyed by it).
- switchboard: the openai SDK against our own gateway (github.com/venkatesh2801/switchboard) at
  SWITCHBOARD_BASE_URL, with a key the gateway issued (SWITCHBOARD_API_KEY) and one of its model
  names (SWITCHBOARD_MODEL). The gateway has the providers' keys. It also retries, changes to a
  backup provider, and hides phone numbers, emails, Aadhaar and PAN from the providers.
check_config() runs at app startup (main.py) and fails with a readable message when the chosen
provider's settings are missing; nothing falls back to another provider by itself.

Errors: one retry after 2 s on a per-minute or upstream 429, a 5xx, a timeout or a connection
error, unless the reply says "x-should-retry: false" (the gateway has already retried). A daily
cap (OpenRouter free-models-per-day / X-RateLimit-Remaining 0 with a far reset,
Gemini PerDay quota) is not retried: it becomes the 503 DAILY_LIMIT_REACHED. Anything else that
fails becomes the 503 ANSWER_SERVICE_UNAVAILABLE. Both 503 texts contain "answer service is busy",
which the frontend shows as the calm busy state (frontend/src/apiErrors.js), never as offline.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from functools import lru_cache
from typing import Any

from dotenv import load_dotenv
from fastapi import HTTPException

load_dotenv()

PROVIDERS = ("openrouter", "gemini", "switchboard")
DEFAULT_PROVIDER = "openrouter"
# The settings a provider of the openai SDK cannot do without (check_config).
REQUIRED_SETTINGS = {
    "openrouter": ("OPENROUTER_API_KEY", "OPENROUTER_MODEL"),
    "switchboard": ("SWITCHBOARD_BASE_URL", "SWITCHBOARD_API_KEY", "SWITCHBOARD_MODEL"),
}
GEMINI_MODEL = "gemini-3.6-flash"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENROUTER_APP_TITLE = "LexBridge"
OPENROUTER_TIMEOUT_SECONDS = 60.0
# Sent with every OpenRouter request (all configured :free models list "reasoning" as supported):
# think briefly, and keep the reasoning out of the reply. Lowers the chance that a reasoning model
# spends max_tokens on thinking and returns content=None. Not a prompt change.
OPENROUTER_REASONING = {"effort": "low", "exclude": True}
# Longer than for OpenRouter: the gateway may try two providers, and on a free server it needs about
# a minute to wake up.
SWITCHBOARD_TIMEOUT_SECONDS = 130.0
# The same idea as OPENROUTER_REASONING, in the form that Groq's gpt-oss models take.
SWITCHBOARD_REASONING_EFFORT = "low"
RETRY_ATTEMPTS = 2
RETRY_PAUSE_SECONDS = 2.0
# An X-RateLimit-Reset further away than this means a daily cap, not a per-minute one.
DAILY_RESET_MIN_SECONDS = 120

ANSWER_SERVICE_UNAVAILABLE = "The answer service is busy or out of quota; try again later."
DAILY_LIMIT_REACHED = "The answer service is busy: the daily limit for new answers is reached; try again tomorrow."

# GET /api/v1/key fields /health/llm passes on (usage and limits only).
KEY_FIELDS = ("free_model_daily_requests", "is_free_tier", "limit", "limit_remaining", "limit_reset",
              "usage", "usage_daily", "usage_weekly", "usage_monthly", "expires_at")

_DAILY_MARKERS = ("per-day", "perday", "per day", "free-models-per-day")


class AnswerServiceUnavailable(HTTPException):
    """The user-facing 503 when the model fails and no cached answer exists. Marked as a wrapper
    so answer_cache.is_quota_error() judges the underlying error, not this message."""

    is_wrapper = True

    def __init__(self, detail: str = ANSWER_SERVICE_UNAVAILABLE) -> None:
        super().__init__(status_code=503, detail=detail)


class LLMText(str):
    """Generated text (a str, also readable as .text) with the provider and model that answered."""

    provider: str
    model: str
    finish_reason: str | None

    def __new__(cls, text: str | None, provider: str, model: str, finish_reason: str | None = None):
        value = super().__new__(cls, text or "")
        value.provider = provider
        value.model = model
        value.finish_reason = finish_reason
        return value

    @property
    def text(self) -> str:
        return str(self)

    @property
    def answered_by(self) -> str:
        return f"{self.provider}:{self.model}"


# --- settings ------------------------------------------------------------------------------------

def active_provider() -> str:
    """The active provider from LLM_PROVIDER (read on every call, so tests and scripts can set it)."""
    value = (os.environ.get("LLM_PROVIDER") or DEFAULT_PROVIDER).strip().lower()
    if value not in PROVIDERS:
        raise RuntimeError(f"LLM_PROVIDER must be one of {', '.join(PROVIDERS)}; got {value!r}.")
    return value


def model(for_provider: str | None = None) -> str:
    """The primary model of a provider (the active one by default). Also the answer-cache model."""
    chosen = for_provider or active_provider()
    if chosen == "gemini":
        return GEMINI_MODEL
    return (os.environ.get(f"{chosen.upper()}_MODEL") or "").strip()


def fallback_models() -> list[str]:
    raw = os.environ.get("OPENROUTER_FALLBACK_MODELS") or ""
    return [name.strip() for name in raw.split(",") if name.strip()]


def check_config() -> None:
    """Fail at startup, with a readable message, if the chosen provider cannot be called."""
    chosen = active_provider()
    if chosen in REQUIRED_SETTINGS:
        try:
            import openai  # noqa: F401  (the client; fail now, not on the first request)
        except ImportError as error:
            raise RuntimeError(
                f"LLM_PROVIDER is '{chosen}' but the openai package is not installed. "
                "Run: pip install -r backend/requirements.txt"
            ) from error
        missing = [name for name in REQUIRED_SETTINGS[chosen] if not os.environ.get(name, "").strip()]
        if missing:
            raise RuntimeError(
                f"{' and '.join(missing)} not set. LLM_PROVIDER is '{chosen}'"
                f"{' (the default)' if chosen == DEFAULT_PROVIDER else ''}: add "
                f"{', '.join(f'{name}=...' for name in missing)} to backend/.env (see .env.example), "
                "or set LLM_PROVIDER=gemini to use Gemini."
            )
    elif not os.environ.get("GEMINI_API_KEY", "").strip():
        raise RuntimeError(
            "GEMINI_API_KEY not found. LLM_PROVIDER is 'gemini': add GEMINI_API_KEY=your_key_here "
            "to backend/.env, or set LLM_PROVIDER=openrouter."
        )


# --- one request ---------------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _gemini_client():
    from google import genai  # imported lazily so tests never build a client

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not found. Add it to backend/.env as GEMINI_API_KEY=your_key_here")
    return genai.Client(api_key=api_key)


@lru_cache(maxsize=1)
def _openrouter_client():
    from openai import OpenAI  # imported lazily so tests never build a client

    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY not found. Add it to backend/.env (see .env.example).")
    return OpenAI(
        api_key=api_key,
        base_url=OPENROUTER_BASE_URL,
        default_headers={
            "HTTP-Referer": os.environ.get("OPENROUTER_SITE_URL") or "http://localhost:5173",
            "X-Title": OPENROUTER_APP_TITLE,
        },
        timeout=OPENROUTER_TIMEOUT_SECONDS,
        max_retries=0,  # retries are ours (generate), so a daily cap is never retried
    )


@lru_cache(maxsize=1)
def _switchboard_client():
    from openai import OpenAI  # imported lazily so tests never build a client

    return OpenAI(
        api_key=os.environ["SWITCHBOARD_API_KEY"].strip(),
        base_url=os.environ["SWITCHBOARD_BASE_URL"].strip(),
        timeout=SWITCHBOARD_TIMEOUT_SECONDS,
        max_retries=0,  # as for OpenRouter
    )


def _gemini_request(prompt: str, system: str | None, max_tokens: int | None,
                    temperature: float | None, timeout: float | None) -> LLMText:
    from google.genai import types

    settings: dict[str, Any] = {}
    if temperature is not None:
        settings["temperature"] = temperature
    if max_tokens is not None:
        settings["max_output_tokens"] = max_tokens
    if system is not None:
        settings["system_instruction"] = system
    if timeout is not None:
        settings["http_options"] = types.HttpOptions(timeout=int(timeout * 1000))
    # No settings: no config at all, exactly the document features' former default request.
    kwargs: dict[str, Any] = {"config": types.GenerateContentConfig(**settings)} if settings else {}
    response = _gemini_client().models.generate_content(model=GEMINI_MODEL, contents=prompt, **kwargs)
    finish = None
    candidates = getattr(response, "candidates", None) or []
    if candidates and getattr(candidates[0], "finish_reason", None) is not None:
        finish = str(getattr(candidates[0].finish_reason, "name", candidates[0].finish_reason)).lower()
    return LLMText(getattr(response, "text", None), "gemini", GEMINI_MODEL, finish)


def _chat_request(client: Any, provider: str, prompt: str, system: str | None, max_tokens: int | None,
                  temperature: float | None, timeout: float | None, **extra: Any) -> LLMText:
    """One chat completion through the openai SDK. extra holds what only this provider takes."""
    primary = model(provider)
    messages = ([{"role": "system", "content": system}] if system is not None else []) + [
        {"role": "user", "content": prompt}]
    kwargs: dict[str, Any] = {"model": primary, "messages": messages, **extra}
    if temperature is not None:
        kwargs["temperature"] = temperature
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens
    if timeout is not None:
        kwargs["timeout"] = timeout
    response = client.chat.completions.create(**kwargs)
    choices = getattr(response, "choices", None) or []
    message = getattr(choices[0], "message", None) if choices else None
    content = getattr(message, "content", None)  # None from a reasoning model that ran out of tokens
    finish = getattr(choices[0], "finish_reason", None) if choices else None
    return LLMText(content, provider, getattr(response, "model", None) or primary, finish)


def _openrouter_request(prompt: str, system: str | None, max_tokens: int | None,
                        temperature: float | None, timeout: float | None) -> LLMText:
    primary = model("openrouter")
    extra_body: dict[str, Any] = {"reasoning": dict(OPENROUTER_REASONING)}
    fallbacks = fallback_models()
    if fallbacks:
        extra_body["models"] = [primary, *[name for name in fallbacks if name != primary]]
    return _chat_request(_openrouter_client(), "openrouter", prompt, system, max_tokens, temperature, timeout,
                         extra_body=extra_body)


def _switchboard_request(prompt: str, system: str | None, max_tokens: int | None,
                         temperature: float | None, timeout: float | None) -> LLMText:
    return _chat_request(_switchboard_client(), "switchboard", prompt, system, max_tokens, temperature, timeout,
                         reasoning_effort=SWITCHBOARD_REASONING_EFFORT)


def request(prompt: str, system: str | None = None, max_tokens: int | None = None,
            temperature: float | None = None, *, provider: str | None = None,
            timeout: float | None = None) -> LLMText:
    """One request, no retry, errors raised as the SDK raised them (eval scripts classify them)."""
    chosen = provider or active_provider()
    if chosen not in PROVIDERS:
        raise RuntimeError(f"provider must be one of {', '.join(PROVIDERS)}; got {chosen!r}.")
    send = {"gemini": _gemini_request, "openrouter": _openrouter_request,
            "switchboard": _switchboard_request}[chosen]
    return send(prompt, system, max_tokens, temperature, timeout)


# --- errors and retry ----------------------------------------------------------------------------

def _error_chain(error: BaseException) -> list[BaseException]:
    chain: list[BaseException] = []
    pending: BaseException | None = error
    while pending is not None and pending not in chain:
        chain.append(pending)
        pending = pending.__cause__ or pending.__context__
    return chain


def _status(error: BaseException) -> int | None:
    for name in ("status_code", "code"):
        value = getattr(error, name, None)
        if isinstance(value, int):
            return value
    return None


def _reply_headers(error: BaseException) -> dict[str, str]:
    """The headers (X-RateLimit-*, x-should-retry) of the HTTP response, and those in OpenRouter's
    error body (metadata.headers)."""
    found: dict[str, str] = {}
    response_headers = getattr(getattr(error, "response", None), "headers", None)
    if response_headers is not None:
        try:
            found.update({str(k).lower(): str(v) for k, v in response_headers.items()})
        except AttributeError:
            pass
    body = getattr(error, "body", None)
    for holder in (body, body.get("error") if isinstance(body, dict) else None):
        metadata = holder.get("metadata") if isinstance(holder, dict) else None
        headers = metadata.get("headers") if isinstance(metadata, dict) else None
        if isinstance(headers, dict):
            found.update({str(k).lower(): str(v) for k, v in headers.items()})
    return found


def is_daily_limit(error: BaseException, now: float | None = None) -> bool:
    """True for a 429 that is a daily cap (retrying in 2 s cannot help), not a per-minute limit."""
    for pending in _error_chain(error):
        if getattr(pending, "is_wrapper", False):
            continue
        if _status(pending) != 429:
            continue
        message = f"{pending} {getattr(pending, 'body', '')}".lower()
        if any(marker in message for marker in _DAILY_MARKERS):
            return True
        headers = _reply_headers(pending)
        if headers.get("x-ratelimit-remaining") == "0":
            try:
                reset = float(headers["x-ratelimit-reset"])
            except (KeyError, ValueError):
                continue
            reset_seconds = reset / 1000 if reset > 1e11 else reset  # OpenRouter sends ms
            if reset_seconds - (time.time() if now is None else now) > DAILY_RESET_MIN_SECONDS:
                return True
    return False


def is_retryable(error: BaseException) -> bool:
    """Per-minute or upstream 429, 408, 5xx, timeouts, connection and unknown errors: retry once.
    Other 4xx (bad key, bad request, unknown model), daily caps and a reply that says not to retry
    (Switchboard sends x-should-retry once it has tried everything): fail straight away."""
    if is_daily_limit(error) or _reply_headers(error).get("x-should-retry") == "false":
        return False
    status = _status(error)
    return status is None or status in (408, 429) or status >= 500


def _describe(error: BaseException) -> str:
    status = _status(error)
    return f"{type(error).__name__}{f' {status}' if status else ''}: {error}"


def generate(prompt: str, system: str | None = None, max_tokens: int | None = None,
             temperature: float | None = None, *, retry_empty: bool = False,
             send: Callable[[str], Any] | None = None) -> LLMText:
    """Generated text from the active provider, with one retry after 2 s on a retryable error.

    retry_empty: an empty answer counts as a failure (the document features). send replaces the
    request (gemini.py passes its own module-level request so scripts and tests can wrap it).
    Raises AnswerServiceUnavailable (503) when every attempt fails."""
    def default_send(text: str) -> LLMText:
        return request(text, system, max_tokens, temperature)

    call = send or default_send
    last_error: BaseException | None = None
    for attempt in range(RETRY_ATTEMPTS):
        try:
            response = call(prompt)
            text = getattr(response, "text", None) or ""
            _log_answer(response, attempt)
            if text.strip() or not retry_empty:
                return response
            last_error = RuntimeError("the model returned an empty answer")
        except Exception as error:
            print(f"LLM error (attempt {attempt + 1}/{RETRY_ATTEMPTS}, provider={active_provider()}): {_describe(error)}",
                  flush=True)
            if is_daily_limit(error):
                raise AnswerServiceUnavailable(DAILY_LIMIT_REACHED) from error
            last_error = error
            if not is_retryable(error):
                break
        if attempt + 1 < RETRY_ATTEMPTS:
            time.sleep(RETRY_PAUSE_SECONDS)
    raise AnswerServiceUnavailable() from last_error


def _log_answer(response: Any, attempt: int) -> None:
    text = getattr(response, "text", None) or ""
    finish = getattr(response, "finish_reason", None)
    who = f"provider={getattr(response, 'provider', active_provider())} model={getattr(response, 'model', '?')}"
    if text.strip():
        print(f"LLM answered: {who} attempt={attempt + 1} chars={len(text)} finish_reason={finish}", flush=True)
    else:
        print(f"LLM returned no text: {who} attempt={attempt + 1} finish_reason={finish}"
              + (" (out of tokens; a reasoning model may have spent them thinking)" if finish == "length" else ""),
              flush=True)


# --- status --------------------------------------------------------------------------------------

def health() -> dict[str, Any]:
    """Provider, model and, for OpenRouter, the key's limits and usage (GET /api/v1/key).
    Only KEY_FIELDS are returned: never the key, its label (part of the key) or account ids."""
    chosen = active_provider()
    result: dict[str, Any] = {"provider": chosen, "model": model(chosen)}
    if chosen != "openrouter":
        return result
    result["fallback_models"] = fallback_models()
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        result["key_check"] = "error: OPENROUTER_API_KEY not set"
        return result
    import httpx

    try:
        reply = httpx.get(f"{OPENROUTER_BASE_URL}/key", headers={"Authorization": f"Bearer {api_key}"},
                          timeout=10.0)
        reply.raise_for_status()
        data = reply.json().get("data") or {}
    except Exception as error:  # status must never fail because OpenRouter is down
        status = getattr(getattr(error, "response", None), "status_code", None)
        result["key_check"] = f"error: {type(error).__name__}{f' {status}' if status else ''}"
        return result
    # An allowlist: the label (part of the key) and account ids (creator_user_id, workspace_id, ...)
    # never leave the server.
    key_info = {name: data[name] for name in KEY_FIELDS if name in data}
    result["key_check"] = "ok"
    result["free_model_daily_requests"] = key_info.get("free_model_daily_requests")
    result["key"] = key_info
    return result
