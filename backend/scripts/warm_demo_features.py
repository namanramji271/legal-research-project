"""Warm the answer cache for the demo's document features (comparison, citation excerpt,
counter-arguments, client summary, case summary) for chosen case names.

Run from the repository root, the day before a demo:
    backend/venv/Scripts/python.exe backend/scripts/warm_demo_features.py demo_features.txt --dry-run
    backend/venv/Scripts/python.exe backend/scripts/warm_demo_features.py demo_features.txt

The jobs file has one job per line, "<kind>: <case name> | <case name> ...", for example
    compare: ABID versus STATE OF U. P. [1990] 1 S.C.R. 12 | KEHAR SINGH AND ORS versus ...
    excerpt: <same 2-3 cases, in the order you will select them>
    counter: <case> | <case>         (each case's counter-argument search query)
    client:  <case>                  (lawyer/judge "Client summary" on a search result)
    summary: <case>                  (lawyer/judge "Summarize" on an upload-page case card)
Blank lines and lines starting with "#" are skipped. Case names must match the corpus exactly
(copy them from the search results).

Each job runs the real endpoint function (documents.py) once with ANSWER_CACHE=read_write, so
the prompts and cache keys are exactly the website's. Every real Gemini request is paced at
least --delay seconds (15) after the previous one; a quota error stops the run cleanly.
--dry-run only reports what is cached: the endpoints run read-only with Gemini replaced by a
guard, so nothing is called or written. A job counts as cached only if its endpoint completes
without reaching Gemini. The citation excerpt's prompt contains the case summaries, so it is
cached only for the same cases in the same order, after their summaries.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import answer_cache  # noqa: E402
import documents  # noqa: E402
import gemini  # noqa: E402
import llm  # noqa: E402

DEFAULT_DELAY_SECONDS = 15.0
KINDS = {
    "compare": ("judge", "Compare (case comparison summaries)"),
    "excerpt": ("judge", "Generate citation excerpt"),
    "counter": ("lawyer or judge", "Find counter-arguments"),
    "client": ("lawyer or judge", "Client summary"),
    "summary": ("lawyer or judge", "Summarize (upload page case card)"),
}

ALREADY = "already cached"
NEW = "newly cached"
MISSING = "not cached"
INVALID = "invalid job"
FAILED = "failed"
NOT_REACHED = "not reached (stopped on quota)"
READY = {ALREADY, NEW}


class NotCached(Exception):
    """Raised by the dry-run guard instead of calling Gemini."""


def parse_jobs(path: Path) -> list[dict[str, Any]]:
    jobs = []
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        kind, sep, rest = line.partition(":")
        names = [n.strip() for n in rest.split("|") if n.strip()] if sep else []
        jobs.append({"line": number, "kind": kind.strip().lower(), "case_names": names, "text": line})
    return jobs


def validate(job: dict[str, Any], lookup: Callable[[str], Any]) -> str | None:
    """Why a job cannot run, or None."""
    kind, names = job["kind"], job["case_names"]
    if kind not in KINDS:
        return f"unknown kind {kind!r} (use {', '.join(KINDS)})"
    if not names:
        return "no case names"
    if kind in ("compare", "excerpt") and not 2 <= len(names) <= 3:
        return "compare/excerpt need 2 or 3 case names"
    if kind in ("client", "summary") and len(names) != 1:
        return f"{kind} takes exactly one case name"
    unknown = [n for n in names if lookup(n) is None]
    if unknown:
        return "not in the corpus: " + "; ".join(unknown)
    return None


def run_endpoint(job: dict[str, Any]) -> Any:
    """The website's endpoint for this job (user=None: role checks are FastAPI dependencies)."""
    kind, names = job["kind"], job["case_names"]
    if kind == "compare":
        return documents.compare_judgments(documents.CompareCasesRequest(case_names=names), user=None)
    if kind == "excerpt":
        return documents.get_citation_excerpt(documents.CompareCasesRequest(case_names=names), user=None)
    if kind == "counter":
        return documents.find_counter_arguments(documents.CounterArgumentsRequest(case_names=names), user=None)
    if kind == "client":
        return documents.get_client_summary(documents.ClientSummaryRequest(case_name=names[0]), user=None)
    if kind == "summary":
        return documents.get_judgment_summary(names[0], user=None)
    raise ValueError(kind)


@contextmanager
def _gemini_replaced(request: Callable[[str], Any]) -> Iterator[None]:
    original = gemini._request_with_retry
    gemini._request_with_retry = request
    try:
        yield
    finally:
        gemini._request_with_retry = original


def is_job_cached(job: dict[str, Any]) -> bool:
    """Run the endpoint read-only with Gemini replaced by a guard: cached iff it never reaches it."""
    def guard(prompt: str):
        raise NotCached(prompt[:60])

    with gemini.use_answer_cache("read_only"), _gemini_replaced(guard):
        try:
            run_endpoint(job)
        except NotCached:
            return False
    return True


def warm(
    jobs: list[dict[str, Any]],
    *,
    dry_run: bool = False,
    delay_seconds: float = DEFAULT_DELAY_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    out: Callable[[str], None] = print,
) -> dict[str, Any]:
    out(f"Model: {llm.model()} ({llm.active_provider()}); cache: {answer_cache.APP_CACHE_DIR}; "
        f"mode: {'dry run (no Gemini calls, no writes)' if dry_run else 'warm (read_write)'}")
    states: list[str] = []
    status = "complete"
    last_request: list[float] = []
    original_request = gemini.request

    def paced_request(prompt: str):
        if last_request and delay_seconds:
            wait = delay_seconds - (clock() - last_request[-1])
            if wait > 0:
                sleep(wait)
        last_request.append(clock())
        return original_request(prompt)

    for index, job in enumerate(jobs, start=1):
        label = f"{index}. line {job['line']}: {job['text']}"
        if status != "complete":
            states.append(NOT_REACHED)
            continue
        problem = validate(job, documents.find_judgment_by_case_name)
        if problem:
            states.append(INVALID)
            out(f"{label}\n   {INVALID}: {problem}")
            continue
        if is_job_cached(job):
            states.append(ALREADY)
            out(f"{label}\n   {ALREADY}")
            continue
        if dry_run:
            states.append(MISSING)
            out(f"{label}\n   {MISSING}")
            continue
        gemini.request = paced_request
        try:
            with gemini.use_answer_cache("read_write"):
                run_endpoint(job)
        except Exception as error:
            info = answer_cache.describe_error(error)
            states.append(FAILED)
            out(f"{label}\n   {FAILED}: {info['type']}: {info['message']}")
            if info["quota"]:
                status = "quota_exhausted"
                out("   Quota exhausted: stopping. Run again later; cached jobs are skipped.")
            continue
        finally:
            gemini.request = original_request
        state = NEW if is_job_cached(job) else FAILED
        states.append(state)
        out(f"{label}\n   {state}")

    _report(jobs, states, dry_run, out)
    return {"status": status, "states": states}


def _report(jobs: list[dict[str, Any]], states: list[str], dry_run: bool, out: Callable[[str], None]) -> None:
    out("")
    out(f"Summary ({'dry run' if dry_run else 'warm'})")
    for state in (ALREADY, NEW, MISSING, INVALID, FAILED, NOT_REACHED):
        if states.count(state):
            out(f"  {state}: {states.count(state)}")
    ready = [(j, s) for j, s in zip(jobs, states) if s in READY]
    out(f"\nWill be served from the cache on the website ({len(ready)} of {len(jobs)}):")
    for job, _state in ready:
        role, action = KINDS[job["kind"]]
        out(f"  + {action} as {role}: {' | '.join(job['case_names'])}")
    rest = [(j, s) for j, s in zip(jobs, states) if s not in READY]
    if rest:
        out("Will NOT be served from the cache (needs Gemini or a fix):")
        for job, state in rest:
            out(f"  - line {job['line']}: {job['text']}  [{state}]")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("jobs_file", type=Path, help="one job per line: <kind>: <case> | <case>")
    parser.add_argument("--dry-run", action="store_true", help="report only; no Gemini call, no writes")
    parser.add_argument("--delay", type=float, default=DEFAULT_DELAY_SECONDS,
                        help="minimum seconds between Gemini requests (default 15)")
    args = parser.parse_args(argv)
    jobs = parse_jobs(args.jobs_file)
    if not jobs:
        parser.error(f"no jobs in {args.jobs_file}")
    result = warm(jobs, dry_run=args.dry_run, delay_seconds=args.delay)
    bad = {FAILED, INVALID}
    return 0 if result["status"] == "complete" and not bad & set(result["states"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
