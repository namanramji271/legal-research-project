"""/ask requires a login, and the persona comes from the token's role (fix/security, audit S1/S2).

The persona string must be exactly what the frontend sent before for each role, so the prompt (and
its answer-cache key) is unchanged. Temporary users DB; ask_question is replaced, so no Gemini.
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

os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-for-ask-auth")
import auth  # noqa: E402
import qa  # noqa: E402

app = FastAPI()
app.include_router(auth.router)
app.include_router(qa.router)

# What the frontend sent as `persona` before fix/security (QuestionPage.jsx: SingleAsk sends the
# role; StudentChat, the student's page, sends "student").
PERSONA_SENT_BEFORE = {"lawyer": "lawyer", "judge": "judge", "public": "public", "student": "student"}


@pytest.fixture()
def calls(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "users_test.db")
    auth.init_users_db()
    seen = []
    monkeypatch.setattr(qa, "ask_question", lambda q, n, persona=None, conversation_history=None: seen.append(persona) or {"answer": "ok"})
    return seen


def _headers(client, role):
    client.post("/auth/signup", json={"username": f"ask_{role}", "password": "a-long-passphrase-1", "role": role})
    token = client.post("/auth/login", json={"username": f"ask_{role}", "password": "a-long-passphrase-1"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_ask_without_a_token_is_401(calls):
    client = TestClient(app)
    assert client.post("/ask", json={"question": "What is murder?"}).status_code == 401
    assert client.post("/ask", json={"question": "What is murder?"}, headers={"Authorization": "Bearer junk"}).status_code == 401
    assert calls == []


@pytest.mark.parametrize("role", sorted(PERSONA_SENT_BEFORE))
def test_persona_comes_from_the_role_and_matches_what_was_sent_before(calls, role):
    client = TestClient(app)
    response = client.post("/ask", json={"question": "What is murder?", "persona": "judge"}, headers=_headers(client, role))
    assert response.status_code == 200
    assert calls == [PERSONA_SENT_BEFORE[role]]


def test_persona_instructions_per_role_are_unchanged():
    for role, sent in PERSONA_SENT_BEFORE.items():
        assert qa.PERSONA_INSTRUCTIONS.get(qa.persona_for_role(role), "") == qa.PERSONA_INSTRUCTIONS.get(sent, "")
    assert qa.PERSONA_INSTRUCTIONS.get("lawyer", "") == "" and qa.PERSONA_INSTRUCTIONS.get("judge", "") == ""
