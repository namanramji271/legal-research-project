"""USERS_DB: with it set, sign-up and login write to that file and backend/data/users.db is not
touched (checked by stat only, never opened). Runs the app's auth in a fresh interpreter, so the
setting is read at import exactly as on a real server start."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-for-users-db")

import auth  # noqa: E402

SCRIPT = """
import auth
from fastapi import FastAPI
from fastapi.testclient import TestClient
print(auth.DB_PATH)
auth.init_users_db()
app = FastAPI()
app.include_router(auth.router)
client = TestClient(app)
r = client.post("/auth/signup", json={"username": "tmpdb_user", "password": "a-long-passphrase-1", "role": "lawyer"})
assert r.status_code in (200, 201), r.text
r = client.post("/auth/login", json={"username": "tmpdb_user", "password": "a-long-passphrase-1"})
assert r.status_code == 200 and r.json()["access_token"], r.text
"""


def _stat(path: Path):
    return (path.stat().st_mtime_ns, path.stat().st_size) if path.exists() else None


def test_users_db_path_default_and_override(tmp_path):
    assert auth.users_db_path({}) == auth.DEFAULT_DB_PATH == BACKEND_DIR / "data" / "users.db"
    assert auth.users_db_path({"USERS_DB": "  "}) == auth.DEFAULT_DB_PATH
    assert auth.users_db_path({"USERS_DB": str(tmp_path / "u.db")}) == tmp_path / "u.db"


def test_signup_and_login_write_to_users_db_only(tmp_path):
    target = tmp_path / "users_tmp.db"
    real = auth.DEFAULT_DB_PATH
    before = _stat(real)
    env = {**os.environ, "USERS_DB": str(target), "JWT_SECRET_KEY": "test-only-secret-for-users-db",
           "RATE_LIMITS": "off"}
    done = subprocess.run([sys.executable, "-c", SCRIPT], cwd=BACKEND_DIR, env=env,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert Path(done.stdout.strip().splitlines()[0]) == target
    with sqlite3.connect(target) as conn:
        assert conn.execute("SELECT role FROM users WHERE username = 'tmpdb_user'").fetchone() == ("lawyer",)
    assert _stat(real) == before
