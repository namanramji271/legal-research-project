"""/ask answer cache (answer_cache.py, ANSWER_CACHE, qa._call_gemini_with_retry). No Gemini calls:
retrieval and the Gemini request (qa._gemini_generate) are monkeypatched, and every test uses a
tmp_path cache folder."""

from __future__ import annotations

import dataclasses
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")

import answer_cache  # noqa: E402
import config  # noqa: E402
import llm  # noqa: E402
import qa  # noqa: E402
from eval import qa_cache  # noqa: E402

REAL_GEMINI_GENERATE = qa._gemini_generate  # before any fixture replaces it

ABID = "ABID versus STATE OF U. P. [1990] 1 S.C.R. 12"
QUESTION = "When is private defence available?"
CHUNKS = [{"case_name": ABID, "court": "Supreme Court of India", "year": 1990, "ipc_sections": ["302"],
           "snippet": "private defence", "chunk_text": "private defence of the body", "score": 9.0}]


class FakeGemini:
    def __init__(self, text: str = f"See {ABID}.", error: Exception | None = None) -> None:
        self.text, self.error, self.prompts = text, error, []

    def __call__(self, prompt: str):
        self.prompts.append(prompt)
        if self.error is not None:
            raise self.error
        return SimpleNamespace(text=self.text)


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Retrieval returns CHUNKS; the cache lives in tmp_path; mode defaults to read_write."""
    cache_dir = tmp_path / "answers"
    gemini = FakeGemini()
    monkeypatch.setattr(answer_cache, "APP_CACHE_DIR", cache_dir)
    monkeypatch.setattr(qa, "retrieve_cases", lambda query, n_cases: [dict(c) for c in CHUNKS])
    monkeypatch.setattr(qa, "_gemini_generate", gemini)

    def set_mode(mode: str) -> None:
        monkeypatch.setattr(config, "SETTINGS", dataclasses.replace(config.SETTINGS, answer_cache=mode))

    set_mode("read_write")
    return SimpleNamespace(cache_dir=cache_dir, gemini=gemini, set_mode=set_mode)


def _prompt(question: str = QUESTION, history=None) -> str:
    return qa.build_prompt(question, CHUNKS, conversation_history=history, translation_note="")


def _seed(cache_dir: Path, answer: str, prompt: str | None = None, cached_at: str = "2026-11-30T09:00:00+00:00"):
    key = answer_cache.cache_key(qa.MODEL_NAME, prompt or _prompt())
    answer_cache.write_cached_answer(key, qa.MODEL_NAME, answer, cache_dir, cached_at=cached_at)
    return key


# --- settings ------------------------------------------------------------------------------------

def test_answer_cache_setting_defaults_to_read_write_and_validates() -> None:
    assert config.load_settings({}).answer_cache == "read_write"
    for mode in ("off", "read_write", "read_only", " READ_ONLY "):
        assert config.load_settings({"ANSWER_CACHE": mode}).answer_cache == mode.strip().lower()
    with pytest.raises(ValueError, match="ANSWER_CACHE"):
        config.load_settings({"ANSWER_CACHE": "sometimes"})


# --- key and eval compatibility --------------------------------------------------------------------

def test_cache_key_formula_is_unchanged() -> None:
    # sha256("gemini-3.6-flash" + "prompt"); existing eval cache entries depend on it.
    assert answer_cache.cache_key("gemini-3.6-flash", "prompt") == qa_cache.cache_key("gemini-3.6-flash", "prompt")
    import hashlib
    assert answer_cache.cache_key("m", "p") == hashlib.sha256(b"mp").hexdigest()


def test_eval_shim_keeps_its_own_cache_folder() -> None:
    assert qa_cache.CACHE_DIR == BACKEND_DIR / "eval" / "cache"
    assert answer_cache.APP_CACHE_DIR == BACKEND_DIR / "cache" / "answers"
    assert qa_cache.cache_path("abc") == BACKEND_DIR / "eval" / "cache" / "abc.json"


def test_old_format_entries_read_and_new_entries_read_by_eval(tmp_path: Path) -> None:
    old = tmp_path / "k1.json"
    old.write_text(json.dumps({"model": "m", "prompt_sha256": "k1", "answer": "old answer"}), encoding="utf-8")
    entry = answer_cache.read_cached_entry("k1", tmp_path)
    assert entry is not None and entry["answer"] == "old answer" and entry["cached_at"]  # mtime fallback
    answer_cache.write_cached_answer("k2", "m", "new answer", tmp_path)
    assert qa_cache.read_cached_answer("k2", tmp_path) == "new answer"
    assert json.loads((tmp_path / "k2.json").read_text(encoding="utf-8"))["cached_at"]


# --- /ask through the cache ------------------------------------------------------------------------

def test_hit_returns_cached_answer_without_calling_gemini(env) -> None:
    _seed(env.cache_dir, f"Cached: see {ABID}.")
    result = qa.ask_question(QUESTION)
    assert env.gemini.prompts == []
    assert result["answer"] == f"Cached: see {ABID}."
    assert result["answer_source"] == "cache"
    assert result["cached_at"] == "2026-11-30T09:00:00+00:00"


def test_miss_calls_gemini_and_saves_answer(env) -> None:
    result = qa.ask_question(QUESTION)
    assert len(env.gemini.prompts) == 1
    assert result["answer_source"] == "gemini" and "cached_at" not in result
    key = answer_cache.cache_key(qa.MODEL_NAME, env.gemini.prompts[0])
    saved = answer_cache.read_cached_entry(key, env.cache_dir)
    assert saved is not None and saved["answer"] == env.gemini.text
    # The second ask is now a hit: no further Gemini call.
    again = qa.ask_question(QUESTION)
    assert len(env.gemini.prompts) == 1 and again["answer_source"] == "cache"


def test_read_only_serves_hits_and_never_writes(env) -> None:
    env.set_mode("read_only")
    result = qa.ask_question(QUESTION)
    assert len(env.gemini.prompts) == 1 and result["answer_source"] == "gemini"
    assert not env.cache_dir.exists()
    _seed(env.cache_dir, "seeded")
    assert qa.ask_question(QUESTION)["answer_source"] == "cache"
    assert len(env.gemini.prompts) == 1
    assert len(list(env.cache_dir.iterdir())) == 1


def test_off_ignores_cache_and_never_writes(env) -> None:
    env.set_mode("off")
    _seed(env.cache_dir, "seeded")
    before = sorted(p.name for p in env.cache_dir.iterdir())
    result = qa.ask_question(QUESTION)
    assert len(env.gemini.prompts) == 1
    assert result["answer"] == env.gemini.text and result["answer_source"] == "gemini"
    assert sorted(p.name for p in env.cache_dir.iterdir()) == before


def test_per_call_override_beats_setting(env) -> None:
    _seed(env.cache_dir, "seeded")
    assert qa.ask_question(QUESTION, answer_cache="off")["answer_source"] == "gemini"
    assert qa.answer_cache_mode() == "read_write"  # override reset after the call
    with pytest.raises(ValueError):
        qa.ask_question(QUESTION, answer_cache="sometimes")


def test_empty_gemini_answer_is_not_cached(env) -> None:
    env.gemini.text = ""
    qa.ask_question(QUESTION)
    assert not env.cache_dir.exists()


def test_citation_checker_runs_on_cached_answer(env) -> None:
    _seed(env.cache_dir, f"See {ABID} and Bachan Singh v. State of Punjab held otherwise.")
    result = qa.ask_question(QUESTION)
    assert result["answer_source"] == "cache"
    assert result["sources_used"] == [ABID]
    assert result["unverified_citations"] == ["Bachan Singh v. State of Punjab"]
    assert result["verified"] is False
    assert result["source_details"][0]["case_name"] == ABID
    assert result["translations"] == []


def test_same_question_with_different_history_is_a_miss(env) -> None:
    _seed(env.cache_dir, "answer without history")
    history = [qa.ConversationTurn(question="What is murder?", answer="Section 300.")]
    result = qa.ask_question(QUESTION, conversation_history=history)
    assert result["answer_source"] == "gemini" and len(env.gemini.prompts) == 1
    assert env.gemini.prompts[0] != _prompt()


def test_gemini_failure_without_cache_gives_clear_503(env, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm.time, "sleep", lambda _s: None)
    calls = []

    class Client:
        class models:  # noqa: N801
            @staticmethod
            def generate_content(**_kwargs):
                calls.append(1)
                raise RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")

    monkeypatch.setattr(qa, "_gemini_generate", REAL_GEMINI_GENERATE)
    monkeypatch.setattr(llm, "_gemini_client", lambda: Client)
    with pytest.raises(qa.HTTPException) as caught:
        qa.ask_question(QUESTION)
    assert caught.value.status_code == 503
    assert caught.value.detail == "The answer service is busy or out of quota; try again later."
    assert len(calls) == 2 and not env.cache_dir.exists()
    assert answer_cache.is_quota_error(caught.value) is True


def test_wrapper_message_alone_is_not_a_quota_error() -> None:
    try:
        try:
            raise ConnectionError("503 UNAVAILABLE: model overloaded")
        except ConnectionError as inner:
            raise qa.AnswerServiceUnavailable() from inner
    except qa.AnswerServiceUnavailable as wrapped:
        assert answer_cache.is_quota_error(wrapped) is False
        assert answer_cache.describe_error(wrapped)["type"] == "ConnectionError"


# --- evaluate_qa.py measures live answers ----------------------------------------------------------

def test_evaluate_qa_forces_answer_cache_off(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from eval import evaluate_qa

    questions = tmp_path / "q.json"
    questions.write_text(json.dumps([{"question": QUESTION, "expected_answerable": True}]), encoding="utf-8")
    seen = []

    def fake_ask(question, **kwargs):
        seen.append(kwargs)
        return {"answer": "x", "verified": True, "unverified_citations": [], "retrieved_sources": []}

    monkeypatch.setattr(evaluate_qa, "QUESTIONS_PATH", questions)
    monkeypatch.setattr(evaluate_qa, "ask_question", fake_ask)
    evaluate_qa.main()
    assert seen == [{"answer_cache": "off"}]
