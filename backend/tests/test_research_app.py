"""My research DELETEs through the full app (CORS + body-size middleware), as a browser sends them.

fix/research-delete: CORS allowed GET/POST/PATCH only, so Chrome's preflight for DELETE got
400 "Disallowed CORS method", the DELETE was never sent and the page said "offline". These tests go
through main.app, not the bare router, so a middleware that blocks a method fails here.
"""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-for-research-app")

ORIGIN = "http://localhost:5173"


def _client(monkeypatch, tmp_path):
    for name in ("LEXBRIDGE_ENV", "CORS_ORIGINS"):
        monkeypatch.delenv(name, raising=False)
    import auth
    import config
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "users_test.db")
    monkeypatch.setattr(config, "check_corpus_built", lambda *args, **kwargs: None)
    import main
    main = importlib.reload(main)
    return main.app, TestClient(main.app)


def _preflight(client, path, method):
    # What Chrome sends before a cross-origin DELETE/PATCH with an Authorization header.
    return client.options(path, headers={"Origin": ORIGIN, "Access-Control-Request-Method": method,
                                         "Access-Control-Request-Headers": "authorization"})


def _signed_in(client):
    user = {"username": "delete_check", "password": "a-long-passphrase-77", "role": "lawyer"}
    client.post("/auth/signup", json=user)
    token = client.post("/auth/login", json={"username": user["username"], "password": user["password"]}).json()["access_token"]
    # The browser's DELETE: Origin and Authorization, no body, no Content-Type.
    return {"Origin": ORIGIN, "Authorization": f"Bearer {token}"}


def test_remove_item_preflight_and_delete_are_204(monkeypatch, tmp_path):
    _, client = _client(monkeypatch, tmp_path)
    headers = _signed_in(client)
    item = client.post("/research/items", json={"kind": "mapping", "ipc": "303", "bns": "104"}, headers=headers).json()["item"]
    path = f"/research/items/{item['id']}"
    pre = _preflight(client, path, "DELETE")
    assert pre.status_code == 200, pre.text
    assert "DELETE" in pre.headers["access-control-allow-methods"]
    response = client.delete(path, headers=headers)
    assert response.status_code == 204 and response.content == b""
    assert response.headers.get("access-control-allow-origin") == ORIGIN
    assert client.get("/research/saved", headers=headers).json()["refs"] == {}


def test_delete_folder_preflight_and_delete_are_204(monkeypatch, tmp_path):
    _, client = _client(monkeypatch, tmp_path)
    headers = _signed_in(client)
    folder = client.post("/research/folders", json={"name": "Private defence"}, headers=headers).json()
    path = f"/research/folders/{folder['id']}"
    assert _preflight(client, path, "DELETE").status_code == 200
    response = client.delete(path, headers=headers)
    assert response.status_code == 204 and response.content == b""
    assert response.headers.get("access-control-allow-origin") == ORIGIN
    assert [f["name"] for f in client.get("/research/folders", headers=headers).json()["folders"]] == ["My research"]


def test_every_route_method_passes_the_preflight(monkeypatch, tmp_path):
    # Every non-GET method any route uses (POST, PATCH, DELETE, ...) must be one CORS allows.
    app, client = _client(monkeypatch, tmp_path)
    checked = set()
    for route_path, operations in app.openapi()["paths"].items():
        for method in sorted(m.upper() for m in operations if m.upper() not in ("GET", "HEAD")):
            path = route_path.replace("{", "").replace("}", "")
            response = _preflight(client, path, method)
            assert response.status_code == 200, f"{method} {route_path}: {response.status_code} {response.text}"
            checked.add(method)
    assert {"POST", "PATCH", "DELETE"} <= checked


def test_a_body_over_the_limit_is_still_413(monkeypatch, tmp_path):
    # The normal bounds stay for requests that do have a body.
    _, client = _client(monkeypatch, tmp_path)
    headers = _signed_in(client)
    response = client.post("/research/folders", content=b"x" * (2 * 1024 * 1024),
                           headers={**headers, "Content-Type": "application/json"})
    assert response.status_code == 413
