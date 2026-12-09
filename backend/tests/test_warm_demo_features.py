"""backend/scripts/warm_demo_features.py. No Gemini calls: gemini.request is a fake, the cache is
tmp_path, the judgment lookup and retrieval are monkeypatched, sleep/clock are fakes."""

from __future__ import annotations

import dataclasses
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
for path in (BACKEND_DIR, BACKEND_DIR / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")

import answer_cache  # noqa: E402
import config  # noqa: E402
import documents  # noqa: E402
import llm  # noqa: E402
import gemini  # noqa: E402
import warm_demo_features as warm  # noqa: E402

A = "ABID versus STATE OF U. P. [1990] 1 S.C.R. 12"
B = "KEHAR SINGH AND ORS versus STATE (DELHI ADMN.) [1988] SUPP. 2 S.C.R. 24"
RECORDS = {name: {"case_name": name, "court": "SC", "year": 1990, "ipc_sections": ["302"],
                  "full_text": f"Judgment of {name}."} for name in (A, B)}
SECTIONED = "Facts: f\nIssue: i\nHeld: h\nSections applied: IPC 302\nOutcome: o"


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
    monkeypatch.setattr(answer_cache, "APP_CACHE_DIR", tmp_path / "answers")
    monkeypatch.setattr(config, "SETTINGS", dataclasses.replace(config.SETTINGS, answer_cache="off"))
    monkeypatch.setattr(documents, "find_judgment_by_case_name", lambda name: RECORDS.get(name))
    monkeypatch.setattr(documents, "retrieve_cases", lambda q, n: [])
    monkeypatch.setattr(llm.time, "sleep", lambda _s: None)
    calls: list[str] = []
    state = SimpleNamespace(error_on=None)

    def fake_request(prompt: str):
        calls.append(prompt)
        if state.error_on and state.error_on in prompt:
            raise RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")
        if "Citable paragraph" in prompt:
            return SimpleNamespace(text=f"As held in {A}.")
        if "Summarise the judgment" in prompt:
            return SimpleNamespace(text=SECTIONED)
        return SimpleNamespace(text="generated")

    monkeypatch.setattr(gemini, "request", fake_request)
    clock, lines = Clock(), []

    def run(text: str, **kwargs):
        path = tmp_path / "jobs.txt"
        path.write_text(text, encoding="utf-8")
        return warm.warm(warm.parse_jobs(path), sleep=clock.sleep, clock=clock, out=lines.append, **kwargs)

    return SimpleNamespace(run=run, calls=calls, state=state, clock=clock, lines=lines, tmp=tmp_path)


def test_parse_jobs_skips_comments_and_splits_names(tmp_path: Path) -> None:
    path = tmp_path / "j.txt"
    path.write_text(f"# demo\ncompare: {A} | {B}\n\nClient:  {A}  \n", encoding="utf-8")
    jobs = warm.parse_jobs(path)
    assert [(j["kind"], j["case_names"], j["line"]) for j in jobs] == [("compare", [A, B], 2), ("client", [A], 4)]


def test_dry_run_never_calls_gemini_or_writes(env) -> None:
    result = env.run(f"compare: {A} | {B}\nclient: {A}\ncounter: {A}\nsummary: {B}\nexcerpt: {A} | {B}\n", dry_run=True)
    assert result["states"] == [warm.MISSING] * 5
    assert env.calls == [] and not (env.tmp / "answers").exists()
    assert "Will be served from the cache on the website (0 of 5)" in "\n".join(env.lines)


def test_invalid_jobs_are_reported_not_run(env) -> None:
    result = env.run(f"compare: {A}\nclient: {A} | {B}\nsummary: NO SUCH CASE\nfoo: {A}\n", dry_run=True)
    assert result["states"] == [warm.INVALID] * 4
    report = "\n".join(env.lines)
    assert "need 2 or 3 case names" in report and "exactly one case name" in report
    assert "not in the corpus: NO SUCH CASE" in report and "unknown kind 'foo'" in report


def test_warm_caches_jobs_paces_requests_and_reports_roles(env) -> None:
    result = env.run(f"compare: {A} | {B}\nexcerpt: {A} | {B}\nclient: {A}\ncounter: {B}\n")
    assert result == {"status": "complete", "states": [warm.NEW] * 4}
    # compare: 2 summaries; excerpt: summaries cached, 1 excerpt; client: 1; counter: 1
    assert len(env.calls) == 5
    assert env.clock.sleeps == [15.0] * 4  # every real request after the first waits
    report = "\n".join(env.lines)
    assert "Compare (case comparison summaries) as judge" in report
    assert "Client summary as lawyer or judge" in report
    assert "(4 of 4)" in report

    env.lines.clear()
    again = env.run(f"compare: {A} | {B}\nexcerpt: {A} | {B}\nclient: {A}\ncounter: {B}\n", dry_run=True)
    assert again["states"] == [warm.ALREADY] * 4 and len(env.calls) == 5


def test_excerpt_depends_on_case_order(env) -> None:
    env.run(f"excerpt: {A} | {B}\n")
    result = env.run(f"excerpt: {B} | {A}\n", dry_run=True)
    assert result["states"] == [warm.MISSING]


def test_stops_cleanly_on_quota(env) -> None:
    env.state.error_on = "explaining a court case to a client"
    result = env.run(f"summary: {A}\nclient: {A}\nsummary: {B}\n")
    assert result["status"] == "quota_exhausted"
    assert result["states"] == [warm.NEW, warm.FAILED, warm.NOT_REACHED]
    assert "Quota exhausted: stopping" in "\n".join(env.lines)


def test_main_exit_codes(env, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = tmp_path / "jobs.txt"
    path.write_text(f"client: {A}\n", encoding="utf-8")
    seen = {}

    def fake_warm(jobs, **kwargs):
        seen.update(kwargs, jobs=jobs)
        return {"status": "complete", "states": [warm.MISSING]}

    monkeypatch.setattr(warm, "warm", fake_warm)
    assert warm.main([str(path), "--dry-run", "--delay", "3"]) == 0
    assert seen["dry_run"] is True and seen["delay_seconds"] == 3.0
