"""backend/scripts/warm_demo_cache.py. No Gemini calls: retrieval and qa._gemini_generate are
monkeypatched, both cache folders are tmp_path, and sleep/clock are fakes."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BACKEND_DIR.parent
for path in (BACKEND_DIR, BACKEND_DIR / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")

import answer_cache  # noqa: E402
import llm  # noqa: E402
import qa  # noqa: E402
import warm_demo_cache as warm  # noqa: E402

ABID = "ABID versus STATE OF U. P. [1990] 1 S.C.R. 12"
CHUNK = {"case_name": ABID, "court": "Supreme Court of India", "year": 1990, "ipc_sections": ["302"],
         "snippet": "private defence", "chunk_text": "private defence of the body", "score": 9.0}


class Clock:
    def __init__(self) -> None:
        self.now, self.sleeps = 0.0, []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Every question retrieves CHUNK except one containing 'gibberish' (no cases)."""
    app_cache, eval_cache = tmp_path / "answers", tmp_path / "eval_cache"
    monkeypatch.setattr(answer_cache, "APP_CACHE_DIR", app_cache)
    monkeypatch.setattr(qa, "retrieve_cases",
                        lambda query, n_cases: [] if "gibberish" in query else [dict(CHUNK)])
    calls: list[str] = []
    errors: dict[str, Exception] = {}

    def fake_gemini(prompt: str):
        calls.append(prompt)
        for marker, error in errors.items():
            if marker in prompt:
                raise error
        return SimpleNamespace(text=f"See {ABID}.")

    monkeypatch.setattr(qa, "_gemini_generate", fake_gemini)
    clock = Clock()
    lines: list[str] = []

    def run(questions, **kwargs):
        kwargs.setdefault("eval_cache_dir", eval_cache)
        return warm.warm(questions, sleep=clock.sleep, clock=clock, out=lines.append, **kwargs)

    return SimpleNamespace(app_cache=app_cache, eval_cache=eval_cache, calls=calls, errors=errors,
                           clock=clock, lines=lines, run=run)


def _key(question: str, persona: str = "lawyer") -> str:
    prompt = qa.build_prompt(question, [CHUNK], persona=persona, conversation_history=[], translation_note="")
    return answer_cache.cache_key(qa.MODEL_NAME, prompt)


def test_read_questions_skips_blank_and_comment_lines(tmp_path: Path) -> None:
    path = tmp_path / "q.txt"
    path.write_text("# demo\nWhat is murder?\n\n  When is private defence available?  \n", encoding="utf-8")
    assert warm.read_questions(path) == ["What is murder?", "When is private defence available?"]


def test_default_persona_matches_frontend_lawyer_request() -> None:
    """QuestionPage.jsx sends {n_results: QA_RESULT_LIMIT, persona: role, conversation_history: []}
    for lawyers, with role defaulting to "lawyer"; the script must build the same prompt.
    (Phase 3b: the body is built in postAsk; the single-answer ask passes role and [].)"""
    source = (REPO_DIR / "frontend" / "src" / "components" / "QuestionPage.jsx").read_text(encoding="utf-8")
    assert re.search(r'const role = auth\?\.role \|\| "lawyer";', source)
    assert re.search(r"const QA_RESULT_LIMIT = (\d+);", source).group(1) == str(warm.WEBSITE_N_RESULTS)
    post_ask = source[source.index("async function postAsk"):source.index("async function postImage")]
    assert "n_results: QA_RESULT_LIMIT" in post_ask
    assert re.search(r"async function postAsk\(question, persona, history", post_ask)
    assert re.search(r"\bpersona,\s*conversation_history: history,", post_ask)
    assert re.search(r"postAsk\(trimmed, role, \[\],", source)
    assert warm.DEFAULT_PERSONA == "lawyer"


def test_warm_saves_misses_paces_calls_and_reports(env) -> None:
    questions = ["What is murder?", "When is private defence available?"]
    result = env.run(questions)
    assert result == {"status": "complete", "states": [warm.NEW, warm.NEW]}
    assert len(env.calls) == 2 and env.clock.sleeps == [15.0]
    assert all(answer_cache.read_cached_entry(_key(q), env.app_cache) for q in questions)
    assert "Persona: 'lawyer'" in env.lines[0]
    report = "\n".join(env.lines)
    assert "Will hit the cache when asked on the website as 'lawyer' (2 of 2)" in report

    # A second run is all hits: no Gemini call, no sleep.
    env.lines.clear()
    again = env.run(questions)
    assert again["states"] == [warm.ALREADY, warm.ALREADY] and len(env.calls) == 2


def test_cached_answer_is_then_served_by_ask_as_the_website_sends_it(env) -> None:
    env.run(["What is murder?"])
    result = qa.ask_question("What is murder?", n_results=5, persona="lawyer", conversation_history=[],
                             answer_cache="read_only")
    assert result["answer_source"] == "cache" and len(env.calls) == 1


def test_stops_cleanly_on_quota(env) -> None:
    env.errors["Question: Q2"] = RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")
    result = env.run(["Q1", "Q2", "Q3"])
    assert result["status"] == "quota_exhausted"
    assert result["states"] == [warm.NEW, warm.FAILED, warm.NOT_REACHED]
    assert not any("Question: Q3" in prompt for prompt in env.calls)
    report = "\n".join(env.lines)
    assert "Quota exhausted: stopping" in report and "(1 of 3)" in report


def test_non_quota_failure_continues(env, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm.time, "sleep", lambda _s: None)
    env.errors["Question: Q1"] = ConnectionError("503 UNAVAILABLE: overloaded")
    result = env.run(["Q1", "Q2"])
    assert result["status"] == "complete" and result["states"] == [warm.FAILED, warm.NEW]


def test_dry_run_never_calls_gemini_or_writes(env) -> None:
    result = env.run(["Q1", "gibberish"], mode="dry_run")
    assert result["states"] == [warm.MISSING, warm.NO_SOURCES]
    assert env.calls == [] and not env.app_cache.exists()


def test_from_eval_cache_copies_exact_key_matches_only(env) -> None:
    answer_cache.write_cached_answer(_key("Q1"), qa.MODEL_NAME, "eval answer", env.eval_cache,
                                     cached_at="2026-11-01T00:00:00+00:00")
    # Same question but a different persona prompt: not an exact key match for 'lawyer'.
    answer_cache.write_cached_answer(_key("Q2", persona="public"), qa.MODEL_NAME, "public", env.eval_cache)
    result = env.run(["Q1", "Q2"], mode="from_eval_cache")
    assert result["states"] == [warm.COPIED, warm.MISSING] and env.calls == []
    copied = answer_cache.read_cached_entry(_key("Q1"), env.app_cache)
    assert copied == {"answer": "eval answer", "cached_at": "2026-11-01T00:00:00+00:00"}
    assert answer_cache.read_cached_entry(_key("Q2"), env.app_cache) is None
    assert "copied: 1; still missing: 1" in "\n".join(env.lines)


def test_other_persona_changes_the_key_for_public(env) -> None:
    env.run(["Q1"], persona="public")
    assert answer_cache.read_cached_entry(_key("Q1", persona="public"), env.app_cache)
    assert answer_cache.read_cached_entry(_key("Q1"), env.app_cache) is None


def test_main_exit_code_and_mode_flags(env, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = tmp_path / "q.txt"
    path.write_text("Q1\n", encoding="utf-8")
    seen = {}

    def fake_warm(questions, **kwargs):
        seen.update(kwargs, questions=questions)
        return {"status": "complete", "states": [warm.MISSING]}

    monkeypatch.setattr(warm, "warm", fake_warm)
    assert warm.main([str(path), "--from-eval-cache"]) == 0
    assert seen["mode"] == "from_eval_cache" and seen["persona"] == "lawyer" and seen["questions"] == ["Q1"]
    assert warm.main([str(path), "--dry-run", "--persona", "student", "--delay", "3"]) == 0
    assert (seen["mode"], seen["persona"], seen["delay_seconds"]) == ("dry_run", "student", 3.0)


# --- --showcase: the two answers GET /landing/showcase reads (QA check v2 T1, B1) -------------------

import landing  # noqa: E402


@pytest.fixture
def showcase_env(env, monkeypatch: pytest.MonkeyPatch):
    """landing retrieves CHUNK too; Gemini is forbidden (any call fails the test)."""
    monkeypatch.setattr(landing, "retrieve_cases", lambda query, n_cases: [dict(CHUNK)])

    def forbidden(*_args, **_kwargs):
        raise AssertionError("--showcase must never call Gemini")

    monkeypatch.setattr(qa, "_gemini_generate", forbidden)
    monkeypatch.setattr(qa, "_call_gemini_with_retry", forbidden)
    return env


def test_showcase_copies_missing_t1_b1_from_eval_cache_without_gemini(showcase_env) -> None:
    questions = landing.qa_questions()
    keys = {qa_id: landing.cache_key_for(q) for qa_id, q in questions.items()}
    answer_cache.write_cached_answer(keys["T1"], qa.MODEL_NAME, "T1 answer", showcase_env.eval_cache,
                                     cached_at="2026-12-01T04:06:10+00:00")
    answer_cache.write_cached_answer(keys["B1"], qa.MODEL_NAME, "B1 answer", showcase_env.eval_cache,
                                     cached_at="2026-12-01T04:01:05+00:00")
    lines: list[str] = []
    result = warm.warm_showcase(eval_cache_dir=showcase_env.eval_cache, out=lines.append)
    assert result == {"status": "complete", "states": {"T1": warm.COPIED, "B1": warm.COPIED}}
    for qa_id, text in (("T1", "T1 answer"), ("B1", "B1 answer")):
        entry = answer_cache.read_cached_entry(keys[qa_id], showcase_env.app_cache)
        assert entry["answer"] == text
    # Second run: already there, nothing rewritten.
    again = warm.warm_showcase(eval_cache_dir=showcase_env.eval_cache, out=lines.append)
    assert again["states"] == {"T1": warm.ALREADY, "B1": warm.ALREADY}
    # The showcase endpoint now serves them, still without Gemini.
    landing.showcase.cache_clear()
    try:
        assert landing.showcase()["answers"]["B1"]["answer"] == "B1 answer"
    finally:
        landing.showcase.cache_clear()


def test_showcase_reports_missing_and_exits_1(showcase_env, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(warm, "EVAL_CACHE_DIR", showcase_env.eval_cache)
    monkeypatch.setattr(warm.warm_showcase, "__kwdefaults__",
                        {"eval_cache_dir": showcase_env.eval_cache, "out": lambda _l: None})
    assert warm.main(["--showcase"]) == 1
    assert not showcase_env.app_cache.exists() or not any(showcase_env.app_cache.iterdir())


def test_showcase_takes_no_questions_file(showcase_env, tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        warm.main(["--showcase", str(tmp_path / "q.txt")])
    with pytest.raises(SystemExit):
        warm.main([])
