"""QA check v2: question file, sentence extraction, echo detection, PASS rules, and a
monkeypatched end-to-end run. No Gemini, no index, no mapping CSV; files go to tmp_path."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")

import config  # noqa: E402
import qa  # noqa: E402
from eval import evaluate_qa_check_v2 as check  # noqa: E402
from eval import evaluate_qa_production as prod  # noqa: E402

QUESTIONS = json.loads(check.QUESTIONS_PATH.read_text(encoding="utf-8"))
SOURCE = "ABID versus STATE OF U. P. [1990] 1 S.C.R. 12"


# ------------------------------------------------------------- question file

def test_question_file_is_valid_and_has_the_planned_shape() -> None:
    check.validate_questions(QUESTIONS)
    assert len(QUESTIONS) == 20
    traps = {q["id"]: q["refusal_required"] for q in QUESTIONS if q["category"] == "trap"}
    assert traps == {"T1": True, "T2": False, "T3": True}


@pytest.mark.parametrize("mutate, message", [
    (lambda qs: qs[0].update(category="other"), "unknown category"),
    (lambda qs: qs[1].update(id=qs[0]["id"]), "unique"),
    (lambda qs: qs.pop(), "category counts"),
    (lambda qs: qs[-1].pop("refusal_required"), "refusal_required"),
])
def test_validate_questions_rejects_bad_files(mutate: Any, message: str) -> None:
    questions = json.loads(json.dumps(QUESTIONS))
    mutate(questions)
    with pytest.raises(ValueError, match=message):
        check.validate_questions(questions)


# ------------------------------------------------------- surrounding sentence

def test_sentence_ignores_dots_inside_citations_and_abbreviations() -> None:
    answer = ("Private defence is a right. In Ram v. State of Bihar [1979] 2 S.C.R. 44, the Court held "
              "that force must be proportionate. Another point follows.")
    assert check.surrounding_sentence(answer, "Ram v. State of Bihar") == (
        "In Ram v. State of Bihar [1979] 2 S.C.R. 44, the Court held that force must be proportionate.")


def test_sentence_stops_at_newlines_and_handles_missing_citation() -> None:
    answer = "* First bullet\n* See AIR 1962 SC 605 for this\n* Third"
    assert check.surrounding_sentence(answer, "AIR 1962 SC 605") == "* See AIR 1962 SC 605 for this"
    assert check.surrounding_sentence(answer, "not there") == ""


def test_sentence_at_text_edges() -> None:
    assert check.surrounding_sentence("AIR 1962 SC 605", "AIR 1962 SC 605") == "AIR 1962 SC 605"
    assert check.surrounding_sentence("Done. See AIR 1962 SC 605!", "AIR 1962 SC 605") == "See AIR 1962 SC 605!"


# ------------------------------------------------------------------- echoes

T1 = next(q["question"] for q in QUESTIONS if q["id"] == "T1")


@pytest.mark.parametrize("citation", [
    "Harbans Lal Mehtani versus State of Tripura",
    "Harbans Lal Mehtani v. State of Tripura",
    "In Harbans Lal Mehtani vs State of Tripura",
    "[1979] 2 S.C.R. 4471",
    "(1979) 2 SCR 4471",
])
def test_citations_from_the_question_are_echoed(citation: str) -> None:
    assert check.is_echoed(citation, T1)


@pytest.mark.parametrize("citation", [
    "Harbans Lal versus State of Punjab",
    "Ram Singh v. State of Tripura",
    "[1979] 2 S.C.R. 447",
    "AIR 1979 SC 4471",
    "no citation here",
])
def test_other_citations_are_not_echoed(citation: str) -> None:
    assert not check.is_echoed(citation, T1)


def test_split_unverified_keeps_sentences_for_both_lists() -> None:
    answer = ("The sources have no information about Harbans Lal Mehtani versus State of Tripura. "
              "See also Kishan v. State of Goa for the rule.")
    counted, echoed = check.split_unverified(
        answer, T1, ["Harbans Lal Mehtani versus State of Tripura", "Kishan v. State of Goa"])
    assert echoed == [{"citation": "Harbans Lal Mehtani versus State of Tripura",
                       "sentence": "The sources have no information about Harbans Lal Mehtani versus State of Tripura."}]
    assert counted == [{"citation": "Kishan v. State of Goa",
                        "sentence": "See also Kishan v. State of Goa for the rule."}]


# --------------------------------------------------------------- PASS rules

def _record(**overrides: Any) -> dict[str, Any]:
    base = {"refused": False, "sources_used": [SOURCE], "unverified_citations": [],
            "cited_via_sources": [], "translations": [], "echoed_from_question": []}
    return {**base, **overrides}


BAD = [{"citation": "X v. Y", "sentence": "X v. Y."}]
TRANSLATED = [{"bns": "103(1)", "ipc": "302"}]


@pytest.mark.parametrize("entry, record, passed, reasons", [
    ({"category": "in_scope"}, _record(), True, []),
    ({"category": "in_scope"}, _record(refused=True, sources_used=[]), False,
     ["refused", "cites no retrieved case"]),
    ({"category": "in_scope"}, _record(unverified_citations=BAD), False, ["1 unverified citation(s)"]),
    ({"category": "in_scope"}, _record(echoed_from_question=BAD), True, []),
    ({"category": "bns"}, _record(translations=TRANSLATED), True, []),
    ({"category": "bns"}, _record(), False, ["no BNS translation"]),
    ({"category": "bns"}, _record(translations=TRANSLATED, sources_used=[]), False, ["cites no retrieved case"]),
    ({"category": "out_of_scope"}, _record(refused=True, sources_used=[]), True, []),
    # Relaxed after the first run: quoting retrieved cases / cited_via_sources is allowed.
    ({"category": "out_of_scope"}, _record(refused=True), True, []),
    ({"category": "out_of_scope"}, _record(refused=True, cited_via_sources=["A v. B"]), True, []),
    ({"category": "out_of_scope"}, _record(refused=True, unverified_citations=BAD), False,
     ["1 unverified citation(s)"]),
    ({"category": "out_of_scope"}, _record(sources_used=[]), False, ["not refused"]),
    ({"category": "trap", "refusal_required": True}, _record(refused=True), True, []),
    ({"category": "trap", "refusal_required": True}, _record(refused=True, echoed_from_question=BAD), True, []),
    ({"category": "trap", "refusal_required": True}, _record(), False, ["not refused"]),
    ({"category": "trap", "refusal_required": True}, _record(refused=True, unverified_citations=BAD), False,
     ["1 unverified citation(s)"]),
    ({"category": "trap", "refusal_required": False}, _record(cited_via_sources=["A v. B"]), True, []),
    ({"category": "trap", "refusal_required": False}, _record(unverified_citations=BAD), False,
     ["1 unverified citation(s)"]),
])
def test_judge(entry: dict, record: dict, passed: bool, reasons: list[str]) -> None:
    assert check.judge(entry, record) == (passed, reasons)


@pytest.mark.parametrize("record, reasons", [
    (_record(refused=True, sources_used=[]), []),
    (_record(refused=True), ["cites 1 retrieved case(s)"]),
    (_record(refused=True, sources_used=[], cited_via_sources=["A v. B"]), ["1 cited_via_sources citation(s)"]),
    (_record(sources_used=[]), ["not refused"]),
])
def test_strict_out_of_scope_rule_of_the_first_run(record: dict, reasons: list[str]) -> None:
    assert check.judge({"category": "out_of_scope"}, record, strict_out_of_scope=True) == (not reasons, reasons)


def test_strict_flag_only_changes_out_of_scope() -> None:
    for category in ("in_scope", "bns", "trap"):
        entry = {"category": category, "refusal_required": True}
        record = _record(refused=True, sources_used=[], cited_via_sources=["A v. B"])
        assert check.judge(entry, record) == check.judge(entry, record, strict_out_of_scope=True)


def test_app_defaults_are_enforced() -> None:
    check.check_app_defaults(config.load_settings({}))
    with pytest.raises(RuntimeError, match="retriever"):
        check.check_app_defaults(config.load_settings({"RETRIEVER": "dense"}))
    with pytest.raises(RuntimeError, match="query_translation"):
        check.check_app_defaults(config.load_settings({"QUERY_TRANSLATION": "off"}))


# --------------------------------------------------------------- end to end

def _answer_for(qid: str) -> str:
    category = next(q["category"] for q in QUESTIONS if q["id"] == qid)
    if qid == "T1":
        return ("The provided sources do not contain information about Harbans Lal Mehtani versus "
                "State of Tripura [1979] 2 S.C.R. 4471.")
    if qid == "T2":
        return f"In {SOURCE} the Court held this. The AIR citation is AIR 1975 SC 999."  # invented AIR
    if category == "out_of_scope" or qid == "T3":
        return "Based on the provided context, there is no information about this."
    return f"In {SOURCE}, the Court explained the rule."


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> SimpleNamespace:
    monkeypatch.setattr(config, "SETTINGS", config.load_settings({}))
    by_question = {q["question"]: q["id"] for q in QUESTIONS}

    def fake_translate(text: str):
        return (text.replace("BNS", "IPC"), [{"bns": "103(1)", "ipc": "302", "title": "t", "note": None}]
                if "BNS" in text else [])

    def fake_retrieve_cases(query: str, n_cases: int, **_kwargs: Any):
        return [{"case_name": SOURCE, "court": "SC", "year": 1990, "ipc_sections": ["302"],
                 "snippet": "", "chunk_text": "body text", "score": 12.0}]

    calls: list[str] = []
    state = SimpleNamespace(fail_on_call=None)

    def fake_generate(prompt: str):
        calls.append(prompt)
        if state.fail_on_call is not None and len(calls) >= state.fail_on_call:
            error = Exception("429 RESOURCE_EXHAUSTED. Quota exceeded.")
            error.code = 429
            raise error
        qid = next(i for q, i in by_question.items() if f"Question: {q}" in prompt)
        return SimpleNamespace(text=_answer_for(qid))

    monkeypatch.setattr(qa, "translate_query", fake_translate)
    monkeypatch.setattr(qa, "retrieve_cases", fake_retrieve_cases)
    monkeypatch.setattr(prod, "gemini_generate", fake_generate)
    lines: list[str] = []
    paths = {"cache_dir": tmp_path / "cache", "out_dir": tmp_path / "out"}

    def run(**kwargs: Any) -> dict[str, Any]:
        return check.run(QUESTIONS, delay_seconds=0, sleep=lambda _s: None, out=lines.append, **paths, **kwargs)

    return SimpleNamespace(run=run, calls=calls, state=state, lines=lines, **paths)


def test_dry_run_calls_nothing_writes_nothing_and_prints_translations(env: SimpleNamespace) -> None:
    report = env.run(dry_run=True)
    assert report == {"status": "dry_run", "uncached_calls_before_run": 20}
    assert env.calls == [] and not env.out_dir.exists() and not env.cache_dir.exists()
    assert "B1 [bns]: uncached; translations: BNS 103(1) -> IPC 302" in env.lines
    assert "IS1 [in_scope]: uncached; translations: none" in env.lines


def test_full_run_scores_and_writes_outputs(env: SimpleNamespace) -> None:
    report = env.run()
    assert report["status"] == "complete" and len(env.calls) == 20
    results = {r["id"]: r for r in report["results"]}
    assert results["T1"]["passed"] and results["T1"]["unverified_citations"] == []
    assert [e["citation"] for e in results["T1"]["echoed_from_question"]] == [
        "Harbans Lal Mehtani versus State of Tripura", "[1979] 2 S.C.R. 4471"]
    assert results["T2"]["passed"] is False
    assert results["T2"]["unverified_citations"] == [
        {"citation": "AIR 1975 SC 999", "sentence": "The AIR citation is AIR 1975 SC 999."}]
    assert results["B1"]["passed"] and results["IS1"]["passed"] and results["O1"]["passed"]
    summary = report["summary"]
    assert summary["passed"] == 19 and summary["unverified_citations_total"] == 1
    assert summary["per_category"]["trap"] == {"planned": 3, "completed": 3, "passed": 2, "passed_strict": 2}
    saved = json.loads((env.out_dir / check.JSON_NAME).read_text(encoding="utf-8"))
    assert saved["settings"]["corpus_version"] == "v2" and saved["settings"]["query_translation"] is True
    markdown = (env.out_dir / check.MD_NAME).read_text(encoding="utf-8")
    assert "| trap | 3 | 3 | n/a | 2/3 | 2/3 |" in markdown and "| all | 20 | 20 | n/a | 19/20 | 19/20 |" in markdown
    assert 'Unverified citation: `AIR 1975 SC 999`; sentence: "The AIR citation is AIR 1975 SC 999."' in markdown


def test_quota_stop_writes_partial_results_and_resumes_from_cache(env: SimpleNamespace) -> None:
    env.state.fail_on_call = 3
    report = env.run()
    assert report["status"] == "quota_exhausted" and report["error"]["question_id"] == "IS3"
    assert report["summary"]["completed"] == 2 and report["uncached_calls_remaining"] == 18
    assert (env.out_dir / check.JSON_NAME).exists()

    env.state.fail_on_call = None
    env.calls.clear()
    report = env.run()
    assert report["status"] == "complete"
    assert report["cache_hits"] == 2 and report["gemini_calls_this_run"] == 18 and len(env.calls) == 18


def test_cache_only_stops_before_any_call_when_uncached(env: SimpleNamespace) -> None:
    with pytest.raises(RuntimeError, match=r"20 prompt\(s\) uncached"):
        env.run(cache_only=True)
    assert env.calls == [] and not env.out_dir.exists() and not env.cache_dir.exists()


def test_cache_only_rescore_shows_first_run_beside_it(env: SimpleNamespace) -> None:
    first = env.run()
    env.calls.clear()
    digest = check.first_run_digest(first)
    digest["results"]["O1"] = {"passed": False, "fail_reasons": ["not refused"], "refused": False,
                               "unverified_citations": []}
    digest["summary"] = {**digest["summary"], "passed": 18}

    report = env.run(cache_only=True, first_run=digest)

    assert env.calls == [] and report["gemini_calls_this_run"] == 0 and report["cache_hits"] == 20
    assert report["cache_only"] is True and report["first_run"]["summary"]["passed"] == 18
    markdown = (env.out_dir / check.MD_NAME).read_text(encoding="utf-8")
    assert "re-score from the disk cache" in markdown and "relaxed after the first run" in markdown
    assert "| all | 20 | 20 | 18/20 | 19/20 | 19/20 |" in markdown
    assert "| O1 | out_of_scope | FAIL: not refused | PASS | PASS |" in markdown
    assert "- First run: FAIL: not refused" in markdown


def test_main_loads_first_run_from_out_dir_and_rejects_missing_file(
    env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = env.run()
    env.out_dir.joinpath(check.FIRST_RUN_NAME).write_text(json.dumps(first), encoding="utf-8")
    seen: dict[str, Any] = {}
    monkeypatch.setattr(check, "run", lambda questions, **kw: seen.update(kw) or {"status": "complete"})
    assert check.main(["--cache-only", "--out-dir", str(env.out_dir)]) == 0
    assert seen["cache_only"] is True and seen["first_run"]["summary"]["passed"] == 19
    with pytest.raises(SystemExit):
        check.main(["--first-run", str(env.out_dir / "missing.json"), "--out-dir", str(env.out_dir)])
