"""POST /mapping/check-text and /mapping/check-file: login for every role, request bounds, a sample
FIR, .txt/.pdf only (the app's own extraction), the extracted text returned for highlighting.
A temporary users DB; every Gemini entry point raises."""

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

os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-for-section-check")
os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")

import auth  # noqa: E402
import documents  # noqa: E402
import gemini  # noqa: E402
import request_limits  # noqa: E402
import section_check as sc  # noqa: E402

app = FastAPI()
app.include_router(auth.router)
app.include_router(sc.router)

ROLES = ("lawyer", "judge", "student", "public")
FIR = ("FIRST INFORMATION REPORT\nFIR No. 0217/2024, P.S. Civil Lines, dated 14/06/2024.\n"
       "Offence: u/s 302/34 IPC. On 13/06/2024 at about 2130 hours the accused persons, armed with "
       "lathis, attacked the deceased. Section 25 of the Arms Act, 1959 also invoked. "
       "After 1 July 2024 the case was re-registered under Section 103(1) read with 3(5) BNS. "
       "Investigation u/s 173 Cr.P.C. Cited: [1983] 2 S.C.R. 690.")


@pytest.fixture(autouse=True)
def no_gemini(monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("the section checker must not call Gemini")
    for name in ("generate_text", "cached_generate"):
        if hasattr(gemini, name):
            monkeypatch.setattr(gemini, name, boom)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "users_test.db")
    auth.init_users_db()
    return TestClient(app)


def _headers(client, role="lawyer"):
    password = "a-long-passphrase-1"
    client.post("/auth/signup", json={"username": f"checker_{role}", "password": password, "role": role})
    token = client.post("/auth/login", json={"username": f"checker_{role}", "password": password}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_without_a_login_it_is_401(client):
    assert client.post("/mapping/check-text", json={"text": "Section 302 IPC"}).status_code == 401
    assert client.post("/mapping/check-text", json={"text": "Section 302 IPC"},
                       headers={"Authorization": "Bearer junk"}).status_code == 401
    files = {"file": ("fir.txt", b"Section 302 IPC", "text/plain")}
    assert client.post("/mapping/check-file", files=files).status_code == 401


@pytest.mark.parametrize("role", ROLES)
def test_every_role_may_check(client, role):
    response = client.post("/mapping/check-text", json={"text": "Section 302 IPC"}, headers=_headers(client, role))
    assert response.status_code == 200
    assert response.json()["sections"][0]["mapped"][0]["section"] == "103(1)"


def test_bounds_are_422(client):
    headers = _headers(client)
    assert client.post("/mapping/check-text", json={"text": "a" * (sc.MAX_CHARS + 1)}, headers=headers).status_code == 422
    assert client.post("/mapping/check-text", json={"text": ""}, headers=headers).status_code == 422
    assert client.post("/mapping/check-text", json={}, headers=headers).status_code == 422
    assert client.post("/mapping/check-text", json={"text": "a" * sc.MAX_CHARS}, headers=headers).status_code == 200


def test_sample_fir(client):
    body = client.post("/mapping/check-text", json={"text": FIR}, headers=_headers(client)).json()
    keys = [(s["code"], s["act"], s["section"]) for s in body["sections"]]
    assert keys == [("IPC", None, "302"), ("IPC", None, "34"), ("other", "Arms Act", "25"),
                    ("BNS", None, "103(1)"), ("BNS", None, "3(5)"), ("other", "CrPC", "173")]
    by_key = {(s["code"], s["section"]): s for s in body["sections"]}
    assert by_key[("IPC", "302")]["collision"]["number"] == "302"
    assert by_key[("BNS", "103(1)")]["mapped"][0]["section"] == "302"
    for ref in body["references"]:
        assert FIR[ref["offset"]:ref["offset"] + ref["length"]] == ref["snippet"]
    assert body["char_count"] == len(FIR) and body["truncated"] is False


def test_txt_upload_returns_the_text_it_checked(client):
    files = {"file": ("fir.txt", FIR.encode("utf-8"), "text/plain")}
    body = client.post("/mapping/check-file", files=files, headers=_headers(client, "public")).json()
    assert body["text"] == FIR and body["filename"] == "fir.txt" and body["truncated"] is False
    for ref in body["references"]:
        assert body["text"][ref["offset"]:ref["offset"] + ref["length"]] == ref["snippet"]
    assert body["sections"][0]["section"] == "302"


def test_long_upload_is_checked_up_to_the_limit(client):
    text = "Section 302 IPC. " + "x" * sc.MAX_CHARS + " Section 307 IPC."
    files = {"file": ("long.txt", text.encode("utf-8"), "text/plain")}
    body = client.post("/mapping/check-file", files=files, headers=_headers(client)).json()
    assert body["truncated"] is True and body["char_count"] == len(text) and len(body["text"]) == sc.MAX_CHARS
    assert [s["section"] for s in body["sections"]] == ["302"]


def test_pdf_uses_the_apps_extraction(client, monkeypatch):
    seen = []
    monkeypatch.setattr(documents, "_extract_pdf_text", lambda data: seen.append(data) or "u/s 302 IPC")
    files = {"file": ("fir.PDF", b"%PDF-1.4 fake", "application/pdf")}
    body = client.post("/mapping/check-file", files=files, headers=_headers(client)).json()
    assert seen == [b"%PDF-1.4 fake"] and body["text"] == "u/s 302 IPC"


@pytest.mark.parametrize("name", ["photo.jpg", "scan.png", "notes.docx", "noext"])
def test_other_files_are_refused(client, name):
    files = {"file": (name, b"Section 302 IPC", "application/octet-stream")}
    response = client.post("/mapping/check-file", files=files, headers=_headers(client))
    assert response.status_code == 400 and ".txt or .pdf" in response.json()["detail"]


def test_non_utf8_text_is_a_clean_400(client):
    files = {"file": ("fir.txt", "Section 302 IPC é".encode("latin-1"), "text/plain")}
    assert client.post("/mapping/check-file", files=files, headers=_headers(client)).status_code == 400


def test_upload_gets_the_upload_size_limit():
    assert request_limits.limit_for("/mapping/check-file") == request_limits.UPLOAD_MAX_BYTES
    assert request_limits.limit_for("/mapping/check-text") == request_limits.BODY_MAX_BYTES
