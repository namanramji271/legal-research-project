"""Warm the /ask answer cache (backend/cache/answers/) with demo questions.

Run from the repository root, the day before a demo:
    backend/venv/Scripts/python.exe backend/scripts/warm_demo_cache.py demo_questions.txt

The file has one question per line; blank lines and lines starting with "#" are skipped.
Each question goes through the real /ask path (qa.ask_question) once, exactly as the website
sends it for the chosen role: n_results=5, no conversation history, persona=<role> (default
"lawyer", the role the frontend uses for a logged-in lawyer; see QuestionPage.jsx). A cached
answer only serves the website when the prompt matches exactly, so warm with the role you will
demo as, on the same corpus and settings the demo server runs with. Follow-up questions (with
conversation history) are not covered.

Answers are cached under the active provider's model (LLM_PROVIDER, llm.model()), the key the
website reads.

Modes:
  default            ask the model for uncached questions, at least --delay seconds apart (15),
                     and save the answers; stops cleanly on a quota error.
  --dry-run          build the prompts and report what is cached; no Gemini call, no writes.
  --from-eval-cache  copy answers from backend/eval/cache whose key matches exactly (same model
                     and identical prompt); never calls the model. Gemini mode only
                     (LLM_PROVIDER=gemini): the eval cache holds Gemini answers.
  --showcase         no questions file: copy the two answers GET /landing/showcase serves (QA check
                     v2 T1 and B1, keys from landing.cache_key_for) from backend/eval/cache into
                     backend/cache/answers/ when missing; never calls Gemini.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import answer_cache  # noqa: E402
import landing  # noqa: E402
import llm  # noqa: E402
import qa  # noqa: E402

# What QuestionPage.jsx executeAsk() sends for lawyer / judge / public (student uses chat).
WEBSITE_N_RESULTS = 5
DEFAULT_PERSONA = "lawyer"
PERSONAS = ("lawyer", "judge", "public", "student")
DEFAULT_DELAY_SECONDS = 15.0
EVAL_CACHE_DIR = BACKEND_DIR / "eval" / "cache"

# Per-question states in the report.
ALREADY = "already cached"
NEW = "newly cached"
COPIED = "copied from eval cache"
MISSING = "not cached"
NO_SOURCES = "no retrieved cases (website answers without Gemini)"
FAILED = "failed"
NOT_REACHED = "not reached (stopped on quota)"
HITS_ON_WEBSITE = {ALREADY, NEW, COPIED}


def read_questions(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.strip().startswith("#")]


class _PromptHook:
    """Replaces qa._call_gemini_with_retry for one ask: records the prompt and returns `respond`."""

    def __init__(self, respond: Callable[[str], Any]) -> None:
        self.respond = respond
        self.prompt: str | None = None

    def __call__(self, prompt: str):
        self.prompt = prompt
        return self.respond(prompt)


def _ask_with_hook(question: str, persona: str, respond: Callable[[str], Any]) -> str | None:
    """Run the real /ask path with the Gemini call replaced; return the prompt (None: no cases)."""
    hook = _PromptHook(respond)
    original = qa._call_gemini_with_retry
    qa._call_gemini_with_retry = hook
    try:
        qa.ask_question(question, n_results=WEBSITE_N_RESULTS, persona=persona,
                        conversation_history=[], answer_cache="off")
    finally:
        qa._call_gemini_with_retry = original
    return hook.prompt


def prompt_for(question: str, persona: str) -> str | None:
    """The exact prompt the website would send to Gemini (retrieval runs; Gemini does not)."""
    return _ask_with_hook(question, persona, lambda _prompt: SimpleNamespace(text=""))


def warm(
    questions: list[str],
    *,
    persona: str = DEFAULT_PERSONA,
    mode: str = "gemini",
    delay_seconds: float = DEFAULT_DELAY_SECONDS,
    eval_cache_dir: Path = EVAL_CACHE_DIR,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    out: Callable[[str], None] = print,
) -> dict[str, Any]:
    """mode: "gemini" (warm), "dry_run" or "from_eval_cache". Returns {"status", "states"}."""
    if mode not in ("gemini", "dry_run", "from_eval_cache"):
        raise ValueError(f"unknown mode {mode!r}")
    if persona not in PERSONAS:
        raise ValueError(f"persona must be one of {', '.join(PERSONAS)}")
    app_cache = answer_cache.APP_CACHE_DIR
    app_model = llm.model()  # the website reads answers cached under the active provider's model
    out(f"Persona: {persona!r} (n_results={WEBSITE_N_RESULTS}, no conversation history); "
        f"model: {app_model}; mode: {mode}; cache: {app_cache}")
    if mode == "from_eval_cache" and app_model != qa.MODEL_NAME:
        out(f"--from-eval-cache copies Gemini answers ({qa.MODEL_NAME}); the active model is {app_model}. "
            "Run it with LLM_PROVIDER=gemini.")
        return {"status": "wrong_provider", "states": []}

    states: list[str] = []
    status = "complete"
    last_call_at: float | None = None
    for index, question in enumerate(questions, start=1):
        if status != "complete":
            states.append(NOT_REACHED)
            continue
        label = f"{index}. {question}"
        try:
            prompt = prompt_for(question, persona)
        except Exception as error:  # retrieval failure: report and go on
            states.append(FAILED)
            out(f"{label}\n   {FAILED}: {type(error).__name__}: {error}")
            continue
        if prompt is None:
            states.append(NO_SOURCES)
            out(f"{label}\n   {NO_SOURCES}")
            continue
        key = answer_cache.cache_key(app_model, prompt)
        if answer_cache.read_cached_entry(key, app_cache) is not None:
            states.append(ALREADY)
            out(f"{label}\n   {ALREADY}")
            continue
        if mode == "dry_run":
            states.append(MISSING)
            out(f"{label}\n   {MISSING}")
            continue
        if mode == "from_eval_cache":
            entry = answer_cache.read_cached_entry(key, eval_cache_dir)
            if entry is None:
                states.append(MISSING)
                out(f"{label}\n   {MISSING} (no eval cache entry with this exact prompt)")
            else:
                answer_cache.write_cached_answer(key, app_model, entry["answer"], app_cache,
                                                 cached_at=entry["cached_at"])
                states.append(COPIED)
                out(f"{label}\n   {COPIED}")
            continue

        # mode == "gemini": the real /ask path with ANSWER_CACHE=read_write (one Gemini call), paced.
        if last_call_at is not None and delay_seconds:
            wait = delay_seconds - (clock() - last_call_at)
            if wait > 0:
                sleep(wait)
        last_call_at = clock()
        try:
            qa.ask_question(question, n_results=WEBSITE_N_RESULTS, persona=persona,
                            conversation_history=[], answer_cache="read_write")
        except Exception as error:
            info = answer_cache.describe_error(error)
            states.append(FAILED)
            out(f"{label}\n   {FAILED}: {info['type']}: {info['message']}")
            if info["quota"]:
                status = "quota_exhausted"
                out("   Quota exhausted: stopping. Run again later; cached questions are skipped.")
            continue
        if answer_cache.read_cached_entry(key, app_cache) is None:
            states.append(FAILED)
            out(f"{label}\n   {FAILED}: answer not saved (empty answer, or retrieval changed); run again")
            continue
        states.append(NEW)
        out(f"{label}\n   {NEW}")

    _report(questions, states, persona, mode, out)
    return {"status": status, "states": states}


def warm_showcase(
    *,
    eval_cache_dir: Path = EVAL_CACHE_DIR,
    out: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Copy the landing showcase answers (T1, B1) from the eval cache into the app cache when they are
    missing there. Keys are the exact prompts /landing/showcase reads; Gemini is never called.
    Returns {"status": "complete" | "missing", "states": {qa_id: state}}."""
    app_cache = answer_cache.APP_CACHE_DIR
    out(f"Landing showcase answers; model: {qa.MODEL_NAME}; from {eval_cache_dir} to {app_cache}")
    states: dict[str, str] = {}
    for qa_id, question in landing.qa_questions().items():
        key = landing.cache_key_for(question)
        if key is None:
            states[qa_id] = NO_SOURCES
        elif answer_cache.read_cached_entry(key, app_cache) is not None:
            states[qa_id] = ALREADY
        else:
            entry = answer_cache.read_cached_entry(key, eval_cache_dir)
            if entry is None:
                states[qa_id] = MISSING
            else:
                answer_cache.write_cached_answer(key, qa.MODEL_NAME, entry["answer"], app_cache,
                                                 cached_at=entry["cached_at"])
                states[qa_id] = COPIED
        out(f"  {qa_id} ({key}): {states[qa_id]}")
    missing = [i for i, s in states.items() if s not in HITS_ON_WEBSITE]
    if missing:
        out(f"Not cached: {', '.join(missing)}. The landing page shows the recorded counts for these; "
            "recreate the eval cache with: python backend/eval/evaluate_qa_check_v2.py")
    return {"status": "missing" if missing else "complete", "states": states}


def _report(questions: list[str], states: list[str], persona: str, mode: str,
            out: Callable[[str], None]) -> None:
    hits = [q for q, s in zip(questions, states) if s in HITS_ON_WEBSITE]
    misses = [(q, s) for q, s in zip(questions, states) if s not in HITS_ON_WEBSITE]
    out("")
    out(f"Summary ({mode}, persona {persona!r})")
    for state in (ALREADY, NEW, COPIED, MISSING, NO_SOURCES, FAILED, NOT_REACHED):
        count = states.count(state)
        if count:
            out(f"  {state}: {count}")
    if mode == "from_eval_cache":
        out(f"  copied: {states.count(COPIED)}; still missing: {states.count(MISSING)}")
    out(f"\nWill hit the cache when asked on the website as {persona!r} "
        f"({len(hits)} of {len(questions)}):")
    for question in hits:
        out(f"  + {question}")
    if misses:
        out("Will NOT hit the cache (needs Gemini):")
        for question, state in misses:
            out(f"  - {question}  [{state}]")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("questions_file", type=Path, nargs="?", help="text file, one question per line")
    parser.add_argument("--persona", choices=PERSONAS, default=DEFAULT_PERSONA,
                        help=f"role the questions will be asked as on the website (default {DEFAULT_PERSONA})")
    parser.add_argument("--delay", type=float, default=DEFAULT_DELAY_SECONDS,
                        help="minimum seconds between Gemini calls (default 15)")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="report only; no Gemini call, no writes")
    group.add_argument("--from-eval-cache", action="store_true",
                       help="copy exact-key matches from backend/eval/cache; never calls Gemini")
    group.add_argument("--showcase", action="store_true",
                       help="copy the landing showcase answers (T1, B1) from backend/eval/cache; "
                            "no questions file; never calls Gemini")
    args = parser.parse_args(argv)

    if args.showcase:
        if args.questions_file is not None:
            parser.error("--showcase takes no questions file")
        return 0 if warm_showcase()["status"] == "complete" else 1
    if args.questions_file is None:
        parser.error("a questions file is required (or use --showcase)")

    questions = read_questions(args.questions_file)
    if not questions:
        parser.error(f"no questions in {args.questions_file}")
    mode = "dry_run" if args.dry_run else "from_eval_cache" if args.from_eval_cache else "gemini"
    result = warm(questions, persona=args.persona, mode=mode, delay_seconds=args.delay)
    return 0 if result["status"] == "complete" and FAILED not in result["states"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
