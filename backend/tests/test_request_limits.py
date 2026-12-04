"""Request bounds and body size limits (fix/security, audit S2/S3).

Every over-limit request fails with a 4xx before retrieval or Gemini: 422 for fields, 413 for bodies.
Temporary users DB (tmp_path); Gemini is never reached (generation is replaced with a failing stub).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-for-request-limits")
import auth  # noqa: E402
import documents  # noqa: E402
import qa  # noqa: E402
import request_limits  # noqa: E402
import search  # noqa: E402

app = FastAPI()
app.add_middleware(request_limits.BodySizeLimit)
for router in (auth.router, qa.router, search.router, documents.router):
    app.include_router(router)


def _no_gemini(*_args, **_kwargs):
    raise AssertionError("Gemini must not be reached by an over-limit request")


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "users_test.db")
    auth.init_users_db()
    monkeypatch.setattr(qa, "ask_question", _no_gemini)
    monkeypatch.setattr(documents.gemini, "generate_text", _no_gemini)
    return TestClient(app)


def _token(client, role="lawyer", username=None):
    username = username or f"limits_{role}"
    client.post("/auth/signup", json={"username": username, "password": "a-long-passphrase-1", "role": role})
    login = client.post("/auth/login", json={"username": username, "password": "a-long-passphrase-1"})
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest.mark.parametrize("n_results", [-3, 0, 11, 5000])
def test_ask_n_results_out_of_range_is_422_not_500(client, n_results):
    response = client.post("/ask", json={"question": "What is murder?", "n_results": n_results}, headers=_token(client))
    assert response.status_code == 422


def test_ask_question_over_2000_chars_is_422(client):
    response = client.post("/ask", json={"question": "a" * (qa.QUESTION_MAX_CHARS + 1)}, headers=_token(client))
    assert response.status_code == 422


def test_ask_history_too_many_turns_or_too_long_is_422(client):
    headers = _token(client, "student")
    turns = [{"question": "q", "answer": "a"}] * (qa.HISTORY_MAX_TURNS_ACCEPTED + 1)
    assert client.post("/ask", json={"question": "Why?", "conversation_history": turns}, headers=headers).status_code == 422
    long_turn = [{"question": "q", "answer": "a" * (qa.HISTORY_ANSWER_MAX_CHARS + 1)}]
    assert client.post("/ask", json={"question": "Why?", "conversation_history": long_turn}, headers=headers).status_code == 422
    bad_shape = [{"question": "q"}]
    assert client.post("/ask", json={"question": "Why?", "conversation_history": bad_shape}, headers=headers).status_code == 422


@pytest.mark.parametrize("n_results,status", [(21, 422), (0, 422), (-3, 422)])
def test_search_n_results_bounded_at_20(client, n_results, status):
    response = client.get("/search", params={"q": "private defence", "n_results": n_results}, headers=_token(client))
    assert response.status_code == status


def test_search_accepts_the_15_the_frontend_asks_for(client, monkeypatch):
    seen = {}

    def fake_retrieve(query, n_results):
        seen["n"] = n_results
        return []

    monkeypatch.setattr(search, "retrieve_cases", fake_retrieve)
    response = client.get("/search", params={"q": "private defence", "n_results": 15}, headers=_token(client))
    assert response.status_code == 200 and seen["n"] == 15


def test_upload_over_10_mb_is_413_before_reading(client):
    big = b"x" * (request_limits.UPLOAD_MAX_BYTES + 1)
    response = client.post("/documents/upload", files={"file": ("big.txt", big, "text/plain")}, headers=_token(client))
    assert response.status_code == 413


def test_chunked_body_without_length_is_stopped_at_the_limit(client):
    headers = {**_token(client), "Content-Type": "application/json"}

    def chunks():
        for _ in range(3):
            yield b" " * (request_limits.BODY_MAX_BYTES // 2 + 1)

    response = client.post("/ask", content=chunks(), headers=headers)
    assert response.status_code == 413


def test_json_body_over_1_mb_is_413(client):
    response = client.post("/ask", content=b"{" + b" " * request_limits.BODY_MAX_BYTES + b"}",
                           headers={**_token(client), "Content-Type": "application/json"})
    assert response.status_code == 413


def test_upload_returns_only_the_first_20000_characters(client, monkeypatch):
    monkeypatch.setattr(documents, "find_related_judgments", lambda text: [])
    text = ("word " * 6000).encode()  # 30,000 characters
    response = client.post("/documents/upload", files={"file": ("long.txt", text, "text/plain")}, headers=_token(client))
    assert response.status_code == 200
    body = response.json()
    assert len(body["extracted_text"]) == documents.UPLOAD_SUMMARY_MAX_CHARS
    assert body["truncated"] is True and body["char_count"] == 30000


def test_summarize_uploaded_rejects_text_over_the_cap(client):
    response = client.post("/documents/summarize-uploaded",
                           json={"extracted_text": "x" * (documents.UPLOAD_SUMMARY_MAX_CHARS + 1)}, headers=_token(client))
    assert response.status_code == 422
