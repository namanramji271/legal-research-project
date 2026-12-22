"""backend/llm.py: provider choice, startup check, OpenRouter and Switchboard request shape, retry
and daily-cap rules, /health/llm. No network: the SDK clients and httpx.get are replaced."""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import llm  # noqa: E402

PRIMARY = "vendor/primary-model:free"
FALLBACKS = "vendor/fallback-a:free, vendor/fallback-b:free"


@pytest.fixture
def openrouter(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """Active provider openrouter with a fake client that answers from a queue."""
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-test0000secret9999")
    monkeypatch.setenv("OPENROUTER_MODEL", PRIMARY)
    monkeypatch.setenv("OPENROUTER_FALLBACK_MODELS", FALLBACKS)
    return fake_client(monkeypatch, "_openrouter_client")


@pytest.fixture
def switchboard(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """The same for the active provider switchboard."""
    monkeypatch.setenv("LLM_PROVIDER", "switchboard")
    monkeypatch.setenv("SWITCHBOARD_BASE_URL", "http://gateway.test/v1")
    monkeypatch.setenv("SWITCHBOARD_API_KEY", "sk-sb-test")
    monkeypatch.setenv("SWITCHBOARD_MODEL", "gpt-oss-20b")
    return fake_client(monkeypatch, "_switchboard_client")


def fake_client(monkeypatch: pytest.MonkeyPatch, name: str) -> SimpleNamespace:
    monkeypatch.setattr(llm.time, "sleep", lambda _s: None)
    state = SimpleNamespace(calls=[], queue=[])

    def create(**kwargs: Any):
        state.calls.append(kwargs)
        item = state.queue.pop(0) if state.queue else "answer"
        if isinstance(item, BaseException):
            raise item
        if isinstance(item, SimpleNamespace):
            return item
        return completion(item)

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(llm, name, lambda: client)
    return state


def completion(content: str | None, model: str = PRIMARY, finish: str = "stop") -> SimpleNamespace:
    message = SimpleNamespace(content=content)
    return SimpleNamespace(model=model, choices=[SimpleNamespace(message=message, finish_reason=finish)])


def openai_error(status: int, message: str, headers: dict[str, str] | None = None,
                 metadata_headers: dict[str, str] | None = None):
    import httpx2
    import openai

    response = httpx2.Response(status, headers=headers or {},
                               request=httpx2.Request("POST", "https://openrouter.ai/api/v1/chat/completions"))
    body: dict[str, Any] = {"message": message, "code": status}
    if metadata_headers:
        body["metadata"] = {"headers": metadata_headers}
    cls = {429: openai.RateLimitError, 401: openai.AuthenticationError,
           400: openai.BadRequestError, 404: openai.NotFoundError}.get(status, openai.InternalServerError)
    return cls(message, response=response, body=body)


# --- settings and startup check ------------------------------------------------------------------

def test_provider_defaults_to_openrouter_and_rejects_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    assert llm.active_provider() == "openrouter"
    monkeypatch.setenv("LLM_PROVIDER", " Gemini ")
    assert llm.active_provider() == "gemini" and llm.model() == llm.GEMINI_MODEL == "gemini-3.6-flash"
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    with pytest.raises(RuntimeError, match="LLM_PROVIDER must be one of openrouter, gemini"):
        llm.check_config()


def test_check_config_fails_clearly_without_openrouter_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("OPENROUTER_MODEL", PRIMARY)
    monkeypatch.setenv("GEMINI_API_KEY", "present-but-not-used")  # never a silent fallback
    with pytest.raises(RuntimeError) as caught:
        llm.check_config()
    assert "OPENROUTER_API_KEY not set" in str(caught.value) and "LLM_PROVIDER=gemini" in str(caught.value)
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    monkeypatch.delenv("OPENROUTER_MODEL")
    with pytest.raises(RuntimeError, match="OPENROUTER_MODEL not set"):
        llm.check_config()
    monkeypatch.setenv("OPENROUTER_MODEL", PRIMARY)
    llm.check_config()


def test_check_config_fails_clearly_without_openai_package(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    monkeypatch.setenv("OPENROUTER_MODEL", PRIMARY)
    monkeypatch.setitem(sys.modules, "openai", None)  # makes "import openai" raise ImportError
    with pytest.raises(RuntimeError) as caught:
        llm.check_config()
    assert "openai package is not installed" in str(caught.value)
    assert "pip install -r backend/requirements.txt" in str(caught.value)
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    llm.check_config()  # gemini mode does not need openai


def test_check_config_gemini_needs_only_gemini_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    llm.check_config()
    monkeypatch.delenv("GEMINI_API_KEY")
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY not found"):
        llm.check_config()


def test_check_config_names_every_missing_switchboard_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "switchboard")
    monkeypatch.setenv("OPENROUTER_API_KEY", "present-but-not-used")
    monkeypatch.setenv("SWITCHBOARD_BASE_URL", "http://gateway.test/v1")
    for name in ("SWITCHBOARD_API_KEY", "SWITCHBOARD_MODEL"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(RuntimeError) as caught:
        llm.check_config()
    assert "SWITCHBOARD_API_KEY and SWITCHBOARD_MODEL not set" in str(caught.value)
    assert "(the default)" not in str(caught.value)
    monkeypatch.setenv("SWITCHBOARD_API_KEY", "k")
    monkeypatch.setenv("SWITCHBOARD_MODEL", "gpt-oss-20b")
    llm.check_config()


# --- OpenRouter request --------------------------------------------------------------------------

def test_openrouter_request_shape_fallbacks_and_answering_model(openrouter: SimpleNamespace) -> None:
    openrouter.queue = [completion("text", model="vendor/fallback-a:free")]
    answer = llm.generate("the prompt", temperature=0)
    sent = openrouter.calls[0]
    assert sent["model"] == PRIMARY and sent["temperature"] == 0
    assert sent["messages"] == [{"role": "user", "content": "the prompt"}]  # prompt untouched, no system
    assert sent["extra_body"] == {"models": [PRIMARY, "vendor/fallback-a:free", "vendor/fallback-b:free"],
                                  "reasoning": {"effort": "low", "exclude": True}}
    assert "max_tokens" not in sent
    assert isinstance(answer, str) and answer == answer.text == "text"
    assert answer.provider == "openrouter" and answer.answered_by == "openrouter:vendor/fallback-a:free"


def test_openrouter_optional_settings(openrouter: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENROUTER_FALLBACK_MODELS")
    llm.generate("p", system="be brief", max_tokens=50)
    sent = openrouter.calls[0]
    assert sent["messages"][0] == {"role": "system", "content": "be brief"} and sent["max_tokens"] == 50
    assert sent["extra_body"] == {"reasoning": {"effort": "low", "exclude": True}} and "temperature" not in sent


def test_openrouter_client_headers_and_no_sdk_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-test")
    llm._openrouter_client.cache_clear()
    try:
        client = llm._openrouter_client()
        assert str(client.base_url).rstrip("/") == llm.OPENROUTER_BASE_URL
        assert client.max_retries == 0
        headers = client.default_headers
        assert headers["X-Title"] == "LexBridge" and headers["HTTP-Referer"]
    finally:
        llm._openrouter_client.cache_clear()


# --- Switchboard request -------------------------------------------------------------------------

def test_switchboard_request_shape_and_answering_model(switchboard: SimpleNamespace) -> None:
    switchboard.queue = [completion("text", model="openai/gpt-oss-20b")]
    answer = llm.generate("the prompt", temperature=0)
    # Nothing that only OpenRouter knows: no fallback models (the gateway has its own), no "reasoning".
    assert switchboard.calls == [{"model": "gpt-oss-20b", "temperature": 0, "reasoning_effort": "low",
                                  "messages": [{"role": "user", "content": "the prompt"}]}]
    assert answer == "text" and answer.answered_by == "switchboard:openai/gpt-oss-20b"
    assert llm.model() == "gpt-oss-20b"  # the answer cache's model
    assert llm.health() == {"provider": "switchboard", "model": "gpt-oss-20b"}


def test_switchboard_client_address_key_and_no_sdk_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SWITCHBOARD_BASE_URL", " http://gateway.test/v1 ")
    monkeypatch.setenv("SWITCHBOARD_API_KEY", " sk-sb-test ")
    llm._switchboard_client.cache_clear()
    try:
        client = llm._switchboard_client()
        assert str(client.base_url).rstrip("/") == "http://gateway.test/v1" and client.api_key == "sk-sb-test"
        assert client.max_retries == 0 and client.timeout == llm.SWITCHBOARD_TIMEOUT_SECONDS
    finally:
        llm._switchboard_client.cache_clear()


def test_no_second_try_when_the_gateway_has_tried_everything(switchboard: SimpleNamespace) -> None:
    switchboard.queue = [openai_error(502, "provider error", headers={"x-should-retry": "false"}), "never reached"]
    with pytest.raises(llm.AnswerServiceUnavailable) as caught:
        llm.generate("p")
    assert len(switchboard.calls) == 1 and caught.value.detail == llm.ANSWER_SERVICE_UNAVAILABLE
    switchboard.calls.clear()
    switchboard.queue = [openai_error(503, "paused, waiting helps"), "second try"]
    assert llm.generate("p") == "second try" and len(switchboard.calls) == 2


def test_empty_content_from_reasoning_model(openrouter: SimpleNamespace, capsys) -> None:
    openrouter.queue = [completion(None, finish="length")]
    answer = llm.generate("p")  # without retry_empty the empty text is returned
    assert answer == "" and answer.finish_reason == "length" and len(openrouter.calls) == 1
    assert "finish_reason=length" in capsys.readouterr().out
    openrouter.calls.clear()
    openrouter.queue = [completion(None, finish="length"), completion(None, finish="length")]
    with pytest.raises(llm.AnswerServiceUnavailable) as caught:
        llm.generate("p", retry_empty=True)  # /ask and the document features
    assert len(openrouter.calls) == 2 and caught.value.detail == llm.ANSWER_SERVICE_UNAVAILABLE


def test_empty_ask_answer_is_the_503_never_blank(openrouter: SimpleNamespace, monkeypatch, tmp_path) -> None:
    import answer_cache
    import qa

    monkeypatch.setattr(qa, "retrieve_cases", lambda query, n_cases: [
        {"case_name": "A versus B [2001] 1 S.C.R. 1", "court": "Supreme Court", "year": 2001,
         "ipc_sections": ["302"], "chunk_text": "text", "snippet": "text"}])
    monkeypatch.setattr(answer_cache, "APP_CACHE_DIR", tmp_path)
    openrouter.queue = [completion(None, finish="length"), completion("", finish="length")]
    with pytest.raises(llm.AnswerServiceUnavailable) as caught:
        qa.ask_question("q", answer_cache="off")
    assert caught.value.status_code == 503 and len(openrouter.calls) == 2


def test_data_policy_404_is_the_clean_503_without_retry(openrouter: SimpleNamespace) -> None:
    openrouter.queue = [openai_error(404, "No endpoints found matching your data policy"), "never reached"]
    with pytest.raises(llm.AnswerServiceUnavailable) as caught:
        llm.generate("p")
    assert len(openrouter.calls) == 1
    assert caught.value.status_code == 503 and caught.value.detail == llm.ANSWER_SERVICE_UNAVAILABLE


# --- retry and the daily cap ---------------------------------------------------------------------

def test_per_minute_429_is_retried_once_then_answers(openrouter: SimpleNamespace, capsys) -> None:
    soon = str(int((time.time() + 30) * 1000))
    openrouter.queue = [openai_error(429, "Rate limit exceeded: free-models-per-min.",
                                     metadata_headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": soon}),
                        "second try"]
    assert llm.generate("p") == "second try" and len(openrouter.calls) == 2
    out = capsys.readouterr().out
    assert "RateLimitError 429" in out and f"LLM answered: provider=openrouter model={PRIMARY} attempt=2" in out


@pytest.mark.parametrize("status", [500, 502, 503])
def test_5xx_twice_is_the_clean_503(openrouter: SimpleNamespace, status: int) -> None:
    openrouter.queue = [openai_error(status, "upstream error"), openai_error(status, "upstream error")]
    with pytest.raises(llm.AnswerServiceUnavailable) as caught:
        llm.generate("p")
    assert len(openrouter.calls) == 2
    assert caught.value.status_code == 503 and caught.value.detail == llm.ANSWER_SERVICE_UNAVAILABLE


def test_timeout_is_retried(openrouter: SimpleNamespace) -> None:
    import httpx2
    import openai

    openrouter.queue = [openai.APITimeoutError(request=httpx2.Request("POST", "https://x")), "ok"]
    assert llm.generate("p") == "ok" and len(openrouter.calls) == 2


@pytest.mark.parametrize("error", [
    pytest.param(lambda: openai_error(429, "Rate limit exceeded: free-models-per-day. Add 10 credits"), id="message"),
    pytest.param(lambda: openai_error(429, "Rate limit exceeded", metadata_headers={
        "X-RateLimit-Limit": "50", "X-RateLimit-Remaining": "0",
        "X-RateLimit-Reset": str(int((time.time() + 6 * 3600) * 1000))}), id="body-headers"),
    pytest.param(lambda: openai_error(429, "Rate limit exceeded", headers={
        "X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(int((time.time() + 6 * 3600) * 1000))}),
        id="http-headers"),
])
def test_daily_cap_is_not_retried_and_says_daily_limit(openrouter: SimpleNamespace, error) -> None:
    openrouter.queue = [error(), "never reached"]
    with pytest.raises(llm.AnswerServiceUnavailable) as caught:
        llm.generate("p")
    assert len(openrouter.calls) == 1
    assert caught.value.status_code == 503 and caught.value.detail == llm.DAILY_LIMIT_REACHED
    # Both 503 texts keep the phrase the frontend shows as "busy" (apiErrors.js BUSY_DETAIL), never "offline".
    assert re.search(r"answer service is busy", llm.DAILY_LIMIT_REACHED, re.I)
    assert re.search(r"answer service is busy", llm.ANSWER_SERVICE_UNAVAILABLE, re.I)


def test_gemini_per_day_quota_is_a_daily_cap() -> None:
    from google.genai import errors

    per_day = errors.ClientError(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message":
                                                 "Quota exceeded for metric generate_content_free_tier_requests, "
                                                 "quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier"}})
    per_minute = errors.ClientError(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message":
                                                    "quotaId: GenerateRequestsPerMinutePerProjectPerModel-FreeTier"}})
    assert llm.is_daily_limit(per_day) and not llm.is_retryable(per_day)
    assert not llm.is_daily_limit(per_minute) and llm.is_retryable(per_minute)


def test_auth_and_bad_request_fail_without_retry(openrouter: SimpleNamespace) -> None:
    for status in (401, 400):
        openrouter.calls.clear()
        openrouter.queue = [openai_error(status, "nope"), "never reached"]
        with pytest.raises(llm.AnswerServiceUnavailable) as caught:
            llm.generate("p")
        assert len(openrouter.calls) == 1 and caught.value.detail == llm.ANSWER_SERVICE_UNAVAILABLE


def test_gemini_provider_request_uses_pinned_model(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def generate_content(**kwargs: Any):
        seen.update(kwargs)
        return SimpleNamespace(text="g", candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"))])

    monkeypatch.setattr(llm, "_gemini_client", lambda: SimpleNamespace(models=SimpleNamespace(
        generate_content=generate_content)))
    answer = llm.generate("prompt")
    assert seen == {"model": "gemini-3.6-flash", "contents": "prompt"}  # no config: the former default request
    assert answer.answered_by == "gemini:gemini-3.6-flash" and answer.finish_reason == "stop"
    llm.generate("prompt", temperature=0)
    assert seen["config"].temperature == 0


# --- /health/llm ---------------------------------------------------------------------------------

def test_health_passes_only_usage_fields_and_daily_requests(openrouter: SimpleNamespace,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    seen: dict[str, Any] = {}

    def fake_get(url: str, headers: dict[str, str], timeout: float):
        seen.update(url=url, headers=headers)
        return httpx.Response(200, request=httpx.Request("GET", url), json={"data": {
            "label": "sk-or-v1-tes...9999", "usage": 0.0, "limit": None, "is_free_tier": True,
            "free_model_daily_requests": {"used": 7, "limit": 50, "remaining": 43},
            "creator_user_id": "user_abc", "workspace_id": "ws-1", "echo": "sk-or-v1-test0000secret9999"}})

    monkeypatch.setattr(httpx, "get", fake_get)
    result = llm.health()
    assert seen["url"] == "https://openrouter.ai/api/v1/key"
    assert result["provider"] == "openrouter" and result["model"] == PRIMARY and result["key_check"] == "ok"
    assert result["fallback_models"] == ["vendor/fallback-a:free", "vendor/fallback-b:free"]
    assert result["free_model_daily_requests"] == {"used": 7, "limit": 50, "remaining": 43}
    assert set(result["key"]) == {"usage", "limit", "is_free_tier", "free_model_daily_requests"}
    assert "secret" not in repr(result) and "sk-or" not in repr(result) and "user_abc" not in repr(result)


def test_health_survives_openrouter_errors(openrouter: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    def failing_get(url: str, **_kwargs: Any):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(httpx, "get", failing_get)
    result = llm.health()
    assert result["key_check"] == "error: ConnectError" and "key" not in result


def test_health_gemini_has_no_key_call(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    monkeypatch.setattr(httpx, "get", lambda *a, **k: pytest.fail("no OpenRouter call in gemini mode"))
    assert llm.health() == {"provider": "gemini", "model": "gemini-3.6-flash"}


def test_health_route_needs_sign_in() -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from llm_health import router

    app = FastAPI()
    app.include_router(router)
    assert TestClient(app).get("/health/llm").status_code == 401


# --- one way in ----------------------------------------------------------------------------------

def test_no_feature_imports_a_provider_sdk() -> None:
    sdk = re.compile(r"^\s*(from\s+google(\.genai)?\s+import\s+genai|from\s+google\.genai|import\s+google\.genai|"
                     r"import\s+openai|from\s+openai)\b", re.M)
    skipped_dirs = {"tests", "venv", "data", "cache", "__pycache__"}  # data/ is never walked
    paths = list(BACKEND_DIR.glob("*.py"))
    for sub in BACKEND_DIR.iterdir():
        if sub.is_dir() and sub.name not in skipped_dirs and not sub.name.startswith("."):
            paths.extend(sub.rglob("*.py"))
    offenders = []
    for path in paths:
        relative = path.relative_to(BACKEND_DIR).as_posix()
        if relative == "llm.py":
            continue
        if sdk.search(path.read_text(encoding="utf-8", errors="replace")):
            offenders.append(relative)
    assert offenders == []
