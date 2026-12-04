"""CORS allow-list, production docs switch, generic user-facing errors (fix/security, S7, S9)."""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-for-app-config")


def _main(monkeypatch, tmp_path, **env):
    for name in ("LEXBRIDGE_ENV", "CORS_ORIGINS"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    import auth
    import config
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "users_test.db")
    # main.py calls config.check_corpus_built() at import; CI has no built corpus, and these tests
    # only exercise app config (CORS, docs, body limit), so the startup check is a no-op here.
    monkeypatch.setattr(config, "check_corpus_built", lambda *args, **kwargs: None)
    import main
    return importlib.reload(main)


def _preflight(client, origin):
    return client.options("/auth/login", headers={"Origin": origin, "Access-Control-Request-Method": "POST",
                                                   "Access-Control-Request-Headers": "content-type"})


def test_cors_allows_only_the_local_frontend_by_default(monkeypatch, tmp_path):
    client = TestClient(_main(monkeypatch, tmp_path).app)
    assert _preflight(client, "http://localhost:5173").headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "access-control-allow-origin" not in _preflight(client, "https://evil.example").headers


def test_cors_origins_come_from_the_environment(monkeypatch, tmp_path):
    client = TestClient(_main(monkeypatch, tmp_path, CORS_ORIGINS="https://lexbridge.example, https://b.example").app)
    assert _preflight(client, "https://b.example").headers.get("access-control-allow-origin") == "https://b.example"
    assert "access-control-allow-origin" not in _preflight(client, "http://localhost:5173").headers


def test_docs_are_on_locally_and_off_in_production(monkeypatch, tmp_path):
    local = TestClient(_main(monkeypatch, tmp_path).app)
    assert local.get("/docs").status_code == 200 and local.get("/openapi.json").status_code == 200
    prod = TestClient(_main(monkeypatch, tmp_path, LEXBRIDGE_ENV="production").app)
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert prod.get(path).status_code == 404


def test_a_413_still_carries_cors_headers(monkeypatch, tmp_path):
    client = TestClient(_main(monkeypatch, tmp_path).app)
    response = client.post("/ask", content=b"x" * (2 * 1024 * 1024),
                           headers={"Origin": "http://localhost:5173", "Content-Type": "application/json"})
    assert response.status_code == 413
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_missing_tesseract_is_a_generic_message_for_users(monkeypatch, caplog):
    import documents
    monkeypatch.setattr(documents, "_TESSERACT_AVAILABLE", False)
    with pytest.raises(HTTPException) as raised, caplog.at_level("ERROR", logger="lexbridge.documents"):
        documents._extract_image_text(b"not an image")
    assert raised.value.status_code == 503
    assert "TESSERACT" not in raised.value.detail.upper() and raised.value.detail == documents.PHOTO_READING_UNAVAILABLE
    assert "TESSERACT_CMD" in caplog.text  # the operator still learns the cause


def test_unknown_case_name_is_not_echoed(monkeypatch):
    import documents
    monkeypatch.setattr(documents, "find_judgment_by_case_name", lambda name: None)
    with pytest.raises(HTTPException) as raised:
        documents.get_judgment_summary("<script>alert(1)</script>", user=None, _limits="user:1")
    assert raised.value.status_code == 404 and "<script>" not in raised.value.detail
