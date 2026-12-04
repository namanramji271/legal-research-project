"""Sign-up rules for new accounts, and login for existing ones (fix/security, audit S5).

New accounts: trimmed, lower-cased usernames of [a-z0-9._-]{3,50}, unique ignoring case; passwords of
at least 10 characters, not among the 10,000 most common, not containing the username.
Existing accounts (made under the old rules) must keep working. Temporary users DB.
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-for-signup-rules")
import auth  # noqa: E402

app = FastAPI()
app.include_router(auth.router)
GOOD = "violet-harbour-42"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "users_test.db")
    auth.init_users_db()
    return TestClient(app)


def _signup(client, username, password=GOOD, role="lawyer"):
    return client.post("/auth/signup", json={"username": username, "password": password, "role": role})


def _field_error(response, field):
    assert response.status_code == 422, response.text
    errors = [e for e in response.json()["detail"] if field in e["loc"]]
    assert errors, response.json()
    return errors[0]["msg"]


def _old_account(username, password, role="lawyer"):
    """An account as the old sign-up stored it (any case, spaces, 8-character password)."""
    conn = auth._get_conn()
    conn.execute("INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
                 (username, auth.hash_password(password), role, datetime.now(timezone.utc).isoformat()))
    conn.commit()
    conn.close()


def _login(client, username, password):
    return client.post("/auth/login", json={"username": username, "password": password})


# --- new accounts ----------------------------------------------------------------------------------

def test_new_username_is_trimmed_and_lower_cased(client):
    response = _signup(client, "  Asha.Rao_1  ")
    assert response.status_code == 201 and response.json()["username"] == "asha.rao_1"
    assert _login(client, "asha.rao_1", GOOD).status_code == 200
    assert _login(client, "  ASHA.RAO_1 ", GOOD).json()["username"] == "asha.rao_1"


@pytest.mark.parametrize("name,message", [
    ("   ", "Enter a username."),
    ("ab", "Use 3 to 50 characters."),
    ("a" * 51, "Use 3 to 50 characters."),
    ("two words", "Use only letters, numbers, dots, underscores and hyphens (no spaces)."),
    ("<b>x</b>", "Use only letters, numbers, dots, underscores and hyphens (no spaces)."),
])
def test_bad_new_usernames_are_422_with_a_plain_message(client, name, message):
    assert _field_error(_signup(client, name), "username") == message


def test_new_username_differing_only_in_case_is_taken(client):
    _old_account("AUD_LAW", "aaaaaaaa")
    response = _signup(client, "aud_law")
    assert response.status_code == 400 and response.json()["detail"] == "Username already taken"
    assert _signup(client, "Asha").status_code == 201
    assert _signup(client, " ASHA ").status_code == 400


@pytest.mark.parametrize("password,message", [
    ("short-9ch", "Use at least 10 characters."),
    ("1234567890", "This password is too common. Choose a less guessable one."),
    ("Password123", "This password is too common. Choose a less guessable one."),
    ("my-asha.rao-pass", "The password must not contain the username."),
])
def test_weak_new_passwords_are_422_under_password(client, password, message):
    assert password.lower() in auth._common_passwords() or "common" not in message
    assert _field_error(_signup(client, "asha.rao", password), "password") == message


def test_the_common_password_list_is_loaded():
    common = auth._common_passwords()
    assert len(common) >= 9000 and {"password123", "qwertyuiop", "1234567890"} <= common


# --- existing accounts keep working --------------------------------------------------------------

def test_old_mixed_case_account_with_8_char_password_still_logs_in(client):
    _old_account("AUD_LAW", "aaaaaaaa")
    for typed in ("AUD_LAW", " AUD_LAW ", "aud_law", "Aud_Law"):
        response = _login(client, typed, "aaaaaaaa")
        assert response.status_code == 200, typed
        assert response.json()["username"] == "AUD_LAW"


def test_old_account_with_spaces_still_logs_in_as_typed(client):
    _old_account("   ", "password")
    _old_account(" padded ", "password")
    assert _login(client, "   ", "password").status_code == 200
    assert _login(client, " padded ", "password").json()["username"] == " padded "
    assert _login(client, "padded", "password").status_code == 200


def test_two_old_accounts_differing_in_case_each_keep_their_exact_login(client):
    _old_account("Bob", "bob-one-pw")
    _old_account("bob", "bob-two-pw")
    assert _login(client, "Bob", "bob-one-pw").json()["username"] == "Bob"
    assert _login(client, "bob", "bob-two-pw").json()["username"] == "bob"
    # Ambiguous ignoring case: no guess, so a wrong-case login is refused instead of picking one.
    assert _login(client, "BOB", "bob-one-pw").status_code == 401


def test_wrong_password_for_an_old_account_is_still_401(client):
    _old_account("AUD_LAW", "aaaaaaaa")
    assert _login(client, "aud_law", "bbbbbbbb").status_code == 401
