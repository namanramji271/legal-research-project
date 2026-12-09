"""GET /landing/showcase: fixed, public, read-only, and never calls Gemini.

Retrieval is replaced by fixture chunks and the app answer cache by tmp_path, so this needs no
corpus, no network and no Gemini key."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import answer_cache  # noqa: E402
import llm  # noqa: E402
import gemini  # noqa: E402
import landing  # noqa: E402
import qa  # noqa: E402

CHUNKS = [
    {"case_name": "ABID versus STATE OF U. P. [1990] 1 S.C.R. 12", "court": "Supreme Court of India",
     "year": 1990, "ipc_sections": ["302"], "snippet": "murder under section 302",
     "chunk_text": "The appellant was convicted of murder under section 302.", "score": 20.0},
    {"case_name": "KASHI RAM & OTHERS versus STATE OF RAJASTHAN [2008] 2 S.C.R. 101",
     "court": "Supreme Court of India", "year": 2008, "ipc_sections": ["96", "103"],
     "snippet": "private defence of property", "chunk_text": "Section 103 private defence of property.",
     "score": 10.0},
]


def _fake_retrieve(query, n_cases, *args, **kwargs):
    return [dict(c) for c in CHUNKS][:n_cases]


@pytest.fixture
def gemini_calls(monkeypatch, tmp_path):
    """Every way the app reaches Gemini, counted; retrieval and the cache directory replaced."""
    calls = []

    def forbidden(*args, **kwargs):
        calls.append(args)
        raise AssertionError("Gemini must never be called by /landing/showcase")

    monkeypatch.setattr(qa, "_gemini_generate", forbidden)
    monkeypatch.setattr(qa, "_call_gemini_with_retry", forbidden)
    monkeypatch.setattr(gemini, "request", forbidden)
    monkeypatch.setattr(gemini, "cached_generate", forbidden)
    monkeypatch.setattr(gemini, "generate_text", forbidden)
    monkeypatch.setattr(llm, "request", forbidden)
    monkeypatch.setattr(landing, "retrieve_cases", _fake_retrieve)
    monkeypatch.setattr(answer_cache, "APP_CACHE_DIR", tmp_path)
    landing.showcase.cache_clear()
    yield calls
    landing.showcase.cache_clear()


def _client():
    app = FastAPI()
    app.include_router(landing.router)
    return TestClient(app)


def test_empty_cache_loads_with_null_answers_and_no_gemini(gemini_calls):
    response = _client().get("/landing/showcase")  # no Authorization header: public
    assert response.status_code == 200
    data = response.json()
    assert data["answers"] == {"T1": None, "B1": None}
    assert data["translation"]["query"] == "Section 103 BNS"
    assert data["translation"]["retrieval_query"] == "Section 302 IPC"
    assert len(data["translation"]["off"]) == 2 and len(data["translation"]["on"]) == 2
    assert data["search_row"]["result"]["case_name"] == CHUNKS[0]["case_name"]
    row = data["translation"]["off"][0]
    assert set(row) == set(landing._RESULT_KEYS) and "chunk_text" not in row and "score" not in row
    assert gemini_calls == []


def test_cached_answers_are_served_and_checked_without_gemini(gemini_calls, tmp_path):
    questions = landing.qa_questions()
    trap = f"Based on the provided context, there is no information about {questions['T1'].split(' in ')[1]}"
    answers = {"T1": trap, "B1": "Murder is punished under Section 302, see ABID versus STATE OF U. P."}
    for qa_id, text in answers.items():
        answer_cache.write_cached_answer(landing.cache_key_for(questions[qa_id]), qa.MODEL_NAME, text, tmp_path)
    data = _client().get("/landing/showcase").json()
    assert data["answers"]["B1"]["answer"] == answers["B1"]
    assert data["answers"]["B1"]["verified"] is True
    assert data["answers"]["B1"]["sources_used"] == [CHUNKS[0]["case_name"]]
    assert data["answers"]["T1"]["refused"] is True
    assert data["answers"]["T1"]["echoed_from_question"]
    assert data["answers"]["T1"]["cached_at"]
    assert gemini_calls == []


def test_prompt_and_key_match_what_ask_question_sends(monkeypatch, gemini_calls):
    """The showcase replays QA check v2 (qa.ask_question defaults), so its keys are that run's keys."""
    sent = []
    monkeypatch.setattr(qa, "retrieve_cases", _fake_retrieve)
    monkeypatch.setattr(qa, "_call_gemini_with_retry", lambda prompt: sent.append(prompt) or type("R", (), {"text": ""})())
    for question in landing.qa_questions().values():
        qa.ask_question(question, n_results=5, context_mode="full")
        assert landing.qa_prompt(question)[0] == sent[-1]
        assert landing.cache_key_for(question) == gemini.cache_key(sent[-1], qa.MODEL_NAME)


def test_fixed_query_no_parameters(gemini_calls):
    route = next(r for r in landing.router.routes if r.path == "/landing/showcase")
    assert route.dependant.query_params == [] and route.dependant.path_params == []
    client = _client()
    plain = client.get("/landing/showcase").json()
    assert client.get("/landing/showcase", params={"q": "Section 420 IPC"}).json() == plain
    assert client.post("/landing/showcase").status_code == 405


def test_questions_come_from_the_qa_check_v2_file():
    questions = landing.qa_questions()
    assert set(questions) == {"T1", "B1"}
    assert "Section 103 BNS" in questions["B1"]
