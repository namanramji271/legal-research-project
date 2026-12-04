"""Rate limits and the daily Gemini cap (fix/security, audit S1/S4; ratelimit.py).

Viva condition: saved answers never count toward the daily cap, and the per-minute limits let a
user click through 6 saved example questions in under a minute without a 429.
Temporary users DB and a temporary answer cache; Gemini is never called.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-for-rate-limits")
os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")
import answer_cache  # noqa: E402
import api_limits  # noqa: E402
import auth  # noqa: E402
import documents  # noqa: E402
import gemini  # noqa: E402
import qa  # noqa: E402
import ratelimit  # noqa: E402

PASSWORD = "a-long-passphrase-1"


def _app():
    app = FastAPI()
    for router in (auth.router, qa.router, documents.router):
        app.include_router(router)
    return app


APP = _app()


@pytest.fixture()
def users(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "users_test.db")
    auth.init_users_db()


@pytest.fixture()
def fake_answers(tmp_path, monkeypatch, users):
    """/ask answers through the real cache layer: prompt "P:<question>", cached for "saved *"
    questions; any other question is a cache miss that reaches the (fake) Gemini."""
    cache_dir = tmp_path / "answers"
    monkeypatch.setattr(answer_cache, "APP_CACHE_DIR", cache_dir)
    for i in range(6):
        key = answer_cache.cache_key(gemini.MODEL_NAME, f"P:saved {i}")
        answer_cache.write_cached_answer(key, gemini.MODEL_NAME, f"saved answer {i}", cache_dir)
    gemini_calls = []

    def fake_gemini(prompt):
        gemini_calls.append(prompt)
        return SimpleNamespace(text="fresh answer")

    def fake_ask(question, n_results=5, persona=None, conversation_history=None):
        with gemini.use_answer_cache("read_only"):
            response = gemini.cached_generate(f"P:{question}", fake_gemini)
        return {"answer": response.text, "answer_source": getattr(response, "answer_source", "gemini")}

    monkeypatch.setattr(qa, "ask_question", fake_ask)
    return gemini_calls


def _login(client, username="rl_user", role="lawyer"):
    client.post("/auth/signup", json={"username": username, "password": PASSWORD, "role": role})
    response = client.post("/auth/login", json={"username": username, "password": PASSWORD})
    body = response.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, f"user:{body and _user_id(body)}"


def _user_id(body):
    return auth.jwt.decode(body["access_token"], auth.JWT_SECRET_KEY, algorithms=[auth.JWT_ALGORITHM])["user_id"]


# --- viva condition ---------------------------------------------------------------------------------

def test_six_saved_example_questions_in_a_minute_never_429_and_never_count(fake_answers):
    client = TestClient(APP)
    headers, user_key = _login(client)
    for i in range(6):
        response = client.post("/ask", json={"question": f"saved {i}"}, headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["answer_source"] == "cache"
    assert fake_answers == []
    assert ratelimit.gemini_calls_today(user_key) == 0


def test_daily_cap_counts_only_requests_that_reach_gemini(fake_answers, monkeypatch):
    monkeypatch.setattr(ratelimit.LIMITS, "gemini_daily_per_user", 2)
    monkeypatch.setattr(ratelimit.LIMITS, "gemini_user_per_minute", 100)
    client = TestClient(APP)
    headers, user_key = _login(client)
    for i in range(6):  # saved: free
        assert client.post("/ask", json={"question": f"saved {i}"}, headers=headers).status_code == 200
    assert client.post("/ask", json={"question": "new one"}, headers=headers).status_code == 200
    assert client.post("/ask", json={"question": "new two"}, headers=headers).status_code == 200
    assert ratelimit.gemini_calls_today(user_key) == 2
    capped = client.post("/ask", json={"question": "new three"}, headers=headers)
    assert capped.status_code == 429 and capped.json()["detail"] == ratelimit.DAILY_CAP
    assert int(capped.headers["Retry-After"]) > 0
    assert len(fake_answers) == 2  # the capped request never reached Gemini
    # Saved answers keep working after the cap.
    assert client.post("/ask", json={"question": "saved 3"}, headers=headers).status_code == 200


def test_daily_cap_is_per_user(fake_answers, monkeypatch):
    monkeypatch.setattr(ratelimit.LIMITS, "gemini_daily_per_user", 1)
    client = TestClient(APP)
    alice, _ = _login(client, "rl_alice")
    bob, _ = _login(client, "rl_bob")
    assert client.post("/ask", json={"question": "a1"}, headers=alice).status_code == 200
    assert client.post("/ask", json={"question": "a2"}, headers=alice).status_code == 429
    assert client.post("/ask", json={"question": "b1"}, headers=bob).status_code == 200


def test_optional_total_daily_cap(fake_answers, monkeypatch):
    monkeypatch.setattr(ratelimit.LIMITS, "gemini_daily_total", 1)
    client = TestClient(APP)
    alice, _ = _login(client, "rl_alice")
    bob, _ = _login(client, "rl_bob")
    assert client.post("/ask", json={"question": "a1"}, headers=alice).status_code == 200
    assert client.post("/ask", json={"question": "b1"}, headers=bob).status_code == 429


# --- per-minute limits --------------------------------------------------------------------------------

def test_per_user_minute_limit_is_a_calm_429_with_retry_after(fake_answers):
    client = TestClient(APP)
    headers, _ = _login(client)
    limit = ratelimit.LIMITS.gemini_user_per_minute
    assert limit >= 6  # the viva click-through must fit
    statuses = [client.post("/ask", json={"question": f"saved {i % 6}"}, headers=headers).status_code
                for i in range(limit + 1)]
    assert statuses[:limit] == [200] * limit and statuses[-1] == 429
    blocked = client.post("/ask", json={"question": "saved 0"}, headers=headers)
    assert blocked.json()["detail"] == ratelimit.TOO_MANY and 0 < int(blocked.headers["Retry-After"]) <= 60


def test_per_ip_minute_limit_covers_several_accounts(fake_answers, monkeypatch):
    monkeypatch.setattr(ratelimit.LIMITS, "gemini_ip_per_minute", 3)
    client = TestClient(APP)
    accounts = [_login(client, f"rl_ip{i}")[0] for i in range(4)]
    statuses = [client.post("/ask", json={"question": "saved 0"}, headers=h).status_code for h in accounts]
    assert statuses == [200, 200, 200, 429]


def test_rate_limits_can_be_switched_off(fake_answers, monkeypatch):
    monkeypatch.setattr(ratelimit.LIMITS, "enabled", False)
    monkeypatch.setattr(ratelimit.LIMITS, "gemini_user_per_minute", 1)
    client = TestClient(APP)
    headers, _ = _login(client)
    assert [client.post("/ask", json={"question": "saved 0"}, headers=headers).status_code for _ in range(3)] == [200] * 3


def test_every_gemini_backed_route_has_the_limits():
    expected = {"/ask", "/judgments/{case_name}/summary", "/judgments/compare", "/judgments/citation-excerpt",
                "/documents/counter-arguments", "/documents/client-summary", "/documents/summarize-uploaded",
                "/documents/explain-image"}

    def calls(dependant):
        yield dependant.call
        for sub in dependant.dependencies:
            yield from calls(sub)

    routes = [*qa.router.routes, *documents.router.routes]
    limited = {route.path for route in routes
               if hasattr(route, "dependant") and api_limits.gemini_limits in set(calls(route.dependant))}
    assert expected <= limited


def test_no_signed_in_user_means_no_cap(monkeypatch):
    """Evals and scripts call Gemini without a request user: never capped, never counted."""
    monkeypatch.setattr(ratelimit.LIMITS, "gemini_daily_per_user", 1)
    for _ in range(3):
        ratelimit.charge_gemini_call()


# --- login (S4) ---------------------------------------------------------------------------------------

def test_25_bad_logins_get_a_429(users):
    client = TestClient(APP)
    client.post("/auth/signup", json={"username": "rl_target", "password": PASSWORD, "role": "lawyer"})
    statuses = [client.post("/auth/login", json={"username": "rl_target", "password": "wrong-password"}).status_code
                for _ in range(25)]
    assert 429 in statuses and set(statuses) <= {401, 429}
    first_429 = statuses.index(429)
    assert first_429 == ratelimit.LIMITS.login_failures_per_user
    assert all(s == 429 for s in statuses[first_429:])


def test_failed_logins_lock_the_username_even_with_the_right_password(users):
    client = TestClient(APP)
    client.post("/auth/signup", json={"username": "rl_target", "password": PASSWORD, "role": "lawyer"})
    for _ in range(ratelimit.LIMITS.login_failures_per_user):
        client.post("/auth/login", json={"username": "rl_target", "password": "wrong-password"})
    locked = client.post("/auth/login", json={"username": "rl_target", "password": PASSWORD})
    assert locked.status_code == 429 and "Retry-After" in locked.headers


def test_a_successful_login_clears_earlier_failures(users):
    client = TestClient(APP)
    client.post("/auth/signup", json={"username": "rl_target", "password": PASSWORD, "role": "lawyer"})
    for _ in range(ratelimit.LIMITS.login_failures_per_user - 1):
        client.post("/auth/login", json={"username": "rl_target", "password": "wrong-password"})
    assert client.post("/auth/login", json={"username": "rl_target", "password": PASSWORD}).status_code == 200
    for _ in range(ratelimit.LIMITS.login_failures_per_user - 1):
        assert client.post("/auth/login", json={"username": "rl_target", "password": "wrong-password"}).status_code == 401


def test_login_attempts_per_ip(users, monkeypatch):
    monkeypatch.setattr(ratelimit.LIMITS, "login_ip_per_minute", 5)
    client = TestClient(APP)
    statuses = [client.post("/auth/login", json={"username": f"nobody{i}", "password": "x" * 10}).status_code
                for i in range(6)]
    assert statuses == [401] * 5 + [429]


# --- the real saved answers (skipped if the corpus or saved answers are not on this machine) ---------

def _cached_lawyer_examples():
    sys.path.insert(0, str(BACKEND_DIR / "scripts"))
    try:
        import warm_demo_cache as warm
    except Exception:
        return []
    source = (BACKEND_DIR.parent / "frontend" / "src" / "components" / "QuestionPage.jsx").read_text(encoding="utf-8")
    questions = list(dict.fromkeys(re.findall(r'"([A-Z][^"\n]{20,}\?)"', source)))
    with gemini.use_answer_cache("read_only"):
        try:
            return [q for q in questions if (p := warm.prompt_for(q, "lawyer")) and gemini.is_cached(p)]
        except Exception:
            return []


def test_real_saved_example_questions_six_clicks_no_429_no_gemini(users, monkeypatch):
    examples = _cached_lawyer_examples()
    if not examples:
        pytest.skip("no saved answers for the lawyer's example questions on this machine")
    calls = []
    monkeypatch.setattr(qa, "_gemini_generate", lambda prompt: calls.append(prompt) or (_ for _ in ()).throw(
        AssertionError("Gemini must not be called for a saved example")))
    real_ask = qa.ask_question
    monkeypatch.setattr(qa, "ask_question",
                        lambda *a, **k: real_ask(*a, **{**k, "answer_cache": "read_only"}))
    client = TestClient(APP)
    headers, user_key = _login(client)
    clicks = [examples[i % len(examples)] for i in range(6)]
    for question in clicks:
        response = client.post("/ask", json={"question": question, "n_results": 5}, headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["answer_source"] == "cache"
    assert calls == [] and ratelimit.gemini_calls_today(user_key) == 0
