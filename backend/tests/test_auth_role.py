"""PATCH /auth/role (fix/legal-trust, audit U1): a signed-in user changes their own role.

Runs on a temporary users DB (tmp_path); never touches backend/data/users.db. Roles stay
self-declared: the endpoint checks only that the role is one of the four, not who the user is.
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

os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-for-auth-role")
import auth  # noqa: E402

app = FastAPI()
app.include_router(auth.router)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "users_test.db")
    auth.init_users_db()
    return TestClient(app)


def _signup(client, username="role_user", role="public"):
    response = client.post("/auth/signup", json={"username": username, "password": "longenough1", "role": role})
    assert response.status_code == 201
    return response.json()


def _claims(token):
    return auth.jwt.decode(token, auth.JWT_SECRET_KEY, algorithms=[auth.JWT_ALGORITHM])


def test_change_role_updates_the_account_and_returns_a_token_for_it(client):
    first = _signup(client)
    response = client.patch("/auth/role", json={"role": "lawyer"},
                            headers={"Authorization": f"Bearer {first['access_token']}"})
    assert response.status_code == 200
    body = response.json()
    assert body["role"] == "lawyer" and body["username"] == "role_user"
    assert _claims(body["access_token"])["role"] == "lawyer"
    # The stored role changed: a fresh login gets the new role.
    login = client.post("/auth/login", json={"username": "role_user", "password": "longenough1"})
    assert login.json()["role"] == "lawyer"


def test_change_role_needs_a_valid_token(client):
    _signup(client)
    assert client.patch("/auth/role", json={"role": "judge"}).status_code == 401
    bad = client.patch("/auth/role", json={"role": "judge"}, headers={"Authorization": "Bearer not.a.token"})
    assert bad.status_code == 401


def test_change_role_rejects_an_unknown_role(client):
    first = _signup(client)
    response = client.patch("/auth/role", json={"role": "admin"},
                            headers={"Authorization": f"Bearer {first['access_token']}"})
    assert response.status_code == 400
    login = client.post("/auth/login", json={"username": "role_user", "password": "longenough1"})
    assert login.json()["role"] == "public"


def test_change_role_only_changes_the_callers_own_account(client):
    alice = _signup(client, "alice_role", "public")
    _signup(client, "bob_role", "student")
    client.patch("/auth/role", json={"role": "judge"}, headers={"Authorization": f"Bearer {alice['access_token']}"})
    bob = client.post("/auth/login", json={"username": "bob_role", "password": "longenough1"})
    assert bob.json()["role"] == "student"


def test_change_role_for_a_deleted_account_is_404(client):
    first = _signup(client)
    conn = auth._get_conn()
    conn.execute("DELETE FROM users WHERE username = ?", ("role_user",))
    conn.commit()
    conn.close()
    response = client.patch("/auth/role", json={"role": "lawyer"},
                            headers={"Authorization": f"Bearer {first['access_token']}"})
    assert response.status_code == 404
