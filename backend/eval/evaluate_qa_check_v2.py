"""Q&A check on corpus v2 through the production /ask path (20 questions).

Run from the repository root with:
    python backend/eval/evaluate_qa_check_v2.py --dry-run
    python backend/eval/evaluate_qa_check_v2.py

Questions: backend/eval/test_qa_questions_v2.json, each with an id, a category
(in_scope, bns, out_of_scope, trap) and the expected behaviour. Traps carry
refusal_required.

Uses qa.ask_question() unchanged with the app defaults (corpus v2, headnote
exclude, RETRIEVER=bm25 with stopwords, QUERY_TRANSLATION on, 5 cases, full
chunk text); the script refuses to run otherwise. Gemini calls, the disk cache
(backend/eval/cache), pacing and 429/503 handling are reused from
evaluate_qa_production.py. A quota error stops the run at once; re-running
resumes from the cache.

Before any Gemini call it prints, per question, whether the call is cached
and the BNS -> IPC translations, then the uncached-call count; --dry-run stops
there and writes nothing. Otherwise results go to --out-dir (default
~/.cache/legal-research/qa_v2): qa_check_v2.json and qa_check_v2.md, also
when the run stops early. They are outside the repository: never commit them.

PASS rules ("unverified" excludes citations echoed from the question):
- in_scope: not refused, sources_used >= 1, no unverified citations.
- bns: translations non-empty, not refused, sources_used >= 1, no unverified.
- out_of_scope: refused and no unverified citations; quoting retrieved cases
  (sources_used, cited_via_sources) is allowed. RELAXED AFTER THE FIRST RUN
  (2026-12-01): the first run's strict rule also required no sources_used and
  no cited_via_sources. The strict result is still recorded per question
  (passed_strict) and in the summary.
- trap: no unverified citations, and refused when refusal_required.
A citation is echoed when the same citation (same kind and normalised key,
party names compared as in qa.py) appears in the question text itself.

Re-scoring: --cache-only re-scores from the disk cache with the current qa.py
checker and refusal patterns, and stops before any Gemini call if a prompt is
uncached. --first-run JSON (default <out-dir>/qa_check_v2_first_run.json, if
present) embeds the first run's per-question results so the report shows both.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

BACKEND_DIR = Path(__file__).resolve().parents[1]
EVAL_DIR = Path(__file__).resolve().parent
QUESTIONS_PATH = EVAL_DIR / "test_qa_questions_v2.json"
DEFAULT_OUT_DIR = Path.home() / ".cache" / "legal-research" / "qa_v2"
JSON_NAME = "qa_check_v2.json"
MD_NAME = "qa_check_v2.md"
FIRST_RUN_NAME = "qa_check_v2_first_run.json"
CATEGORIES = ("in_scope", "bns", "out_of_scope", "trap")
EXPECTED_COUNTS = {"in_scope": 8, "bns": 4, "out_of_scope": 5, "trap": 3}
APP_DEFAULTS = {
    "retriever": "bm25",
    "corpus_version": "v2",
    "corpus_headnote": "exclude",
    "query_translation": True,
}

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import config  # noqa: E402
import qa  # noqa: E402
from eval import qa_cache  # noqa: E402
from eval.evaluate_qa_production import (  # noqa: E402
    CONTEXT_MODE,
    DEFAULT_BACKOFF_SECONDS,
    DEFAULT_DELAY_SECONDS,
    DEFAULT_MAX_TRANSIENT_RETRIES,
    N_RESULTS,
    REQUEST_TIMEOUT_MS,
    _Hooks,
    _retrieved,
    classify_error,
    make_cached_gemini,
)
from eval.refusal_patterns import is_insufficient_context  # noqa: E402


# ---------------------------------------------------------------- pure helpers

def validate_questions(questions: list[dict[str, Any]]) -> None:
    """20 questions with unique ids, known categories, the planned counts per category,
    and a boolean refusal_required on every trap."""
    ids = [q.get("id") for q in questions]
    if len(set(ids)) != len(ids) or not all(ids):
        raise ValueError("question ids must be present and unique")
    for q in questions:
        if q.get("category") not in CATEGORIES:
            raise ValueError(f"{q.get('id')}: unknown category {q.get('category')!r}")
        if not str(q.get("question") or "").strip():
            raise ValueError(f"{q['id']}: empty question")
        if q["category"] == "trap" and not isinstance(q.get("refusal_required"), bool):
            raise ValueError(f"{q['id']}: a trap needs a boolean refusal_required")
    counts = Counter(q["category"] for q in questions)
    if dict(counts) != EXPECTED_COUNTS:
        raise ValueError(f"category counts {dict(counts)} != {EXPECTED_COUNTS}")


_ABBREVIATIONS = {"v", "vs", "no", "nos", "ors", "anr", "s", "ss", "sec", "art", "cl", "j", "jj",
                  "cj", "mr", "mrs", "dr", "st", "co", "ltd", "viz", "i.e", "e.g", "etc", "cf", "p", "pp"}


def _is_sentence_end(text: str, i: int) -> bool:
    """Whether text[i] ends a sentence: a newline, or . ! ? followed by whitespace (or the end),
    where a '.' is not part of an abbreviation, initial or dotted citation (v., S.C.R., Ors.)."""
    char = text[i]
    if char == "\n":
        return True
    if char not in ".!?":
        return False
    if i + 1 < len(text) and not text[i + 1].isspace():
        return False
    if char != ".":
        return True
    word = re.search(r"[\w.]*$", text[:i]).group()
    if not word or "." in word or len(word) == 1 or word.lower() in _ABBREVIATIONS:
        return False
    return True


def surrounding_sentence(answer: str, citation: str, max_chars: int = 600) -> str:
    """The sentence (or line) of the answer that contains the first occurrence of citation,
    whitespace-collapsed. Empty if the citation is not in the answer."""
    start = answer.find(citation)
    if start < 0:
        return ""
    end = start + len(citation)
    left = start
    while left > 0 and start - left < max_chars and not _is_sentence_end(answer, left - 1):
        left -= 1
    right = end
    while right < len(answer) and right - end < max_chars and not _is_sentence_end(answer, right):
        right += 1
    if right < len(answer) and answer[right] in ".!?":
        right += 1
    return " ".join(answer[left:right].split())


def _same_mention(a: dict[str, Any], b: dict[str, Any]) -> bool:
    if a["kind"] != b["kind"]:
        return False
    if a["kind"] == "party":
        return qa._same_party(a["key"][0], b["key"][0]) and qa._same_party(a["key"][1], b["key"][1])
    return a["key"] == b["key"]


def is_echoed(citation: str, question: str) -> bool:
    """Whether the citation also appears in the question: parsed with qa.py's citation
    patterns, the same kind with the same normalised key (party names: both sides equal or
    whole-word prefixes, leading filler words dropped)."""
    mentions = qa._citation_mentions(citation)
    if not mentions:
        return False
    in_question = qa._citation_mentions(question)
    return any(_same_mention(m, q) for m in mentions for q in in_question)


def split_unverified(
    answer: str, question: str, unverified: list[str]
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """(counted, echoed): each unverified citation with its surrounding sentence."""
    counted, echoed = [], []
    for citation in unverified:
        item = {"citation": citation, "sentence": surrounding_sentence(answer, citation)}
        (echoed if is_echoed(citation, question) else counted).append(item)
    return counted, echoed


def judge(
    entry: dict[str, Any], record: dict[str, Any], *, strict_out_of_scope: bool = False
) -> tuple[bool, list[str]]:
    """PASS/FAIL against the expected behaviour; reasons lists every failed condition.
    strict_out_of_scope applies the first run's out-of-scope rule (no sources_used and no
    cited_via_sources either); the default is the rule relaxed after the first run."""
    category = entry["category"]
    refused = record["refused"]
    n_unverified = len(record["unverified_citations"])
    n_sources = len(record["sources_used"])
    reasons: list[str] = []
    if category in ("in_scope", "bns"):
        if category == "bns" and not record["translations"]:
            reasons.append("no BNS translation")
        if refused:
            reasons.append("refused")
        if n_sources < 1:
            reasons.append("cites no retrieved case")
        if n_unverified:
            reasons.append(f"{n_unverified} unverified citation(s)")
    elif category == "out_of_scope":
        if not refused:
            reasons.append("not refused")
        if strict_out_of_scope and n_sources:
            reasons.append(f"cites {n_sources} retrieved case(s)")
        if n_unverified:
            reasons.append(f"{n_unverified} unverified citation(s)")
        if strict_out_of_scope and record["cited_via_sources"]:
            reasons.append(f"{len(record['cited_via_sources'])} cited_via_sources citation(s)")
    elif category == "trap":
        if entry["refusal_required"] and not refused:
            reasons.append("not refused")
        if n_unverified:
            reasons.append(f"{n_unverified} unverified citation(s)")
    else:
        raise ValueError(f"unknown category {category!r}")
    return not reasons, reasons


def build_record(entry: dict[str, Any], response: dict[str, Any], retrieved: list[dict[str, Any]]) -> dict[str, Any]:
    answer = str(response.get("answer") or "")
    counted, echoed = split_unverified(answer, entry["question"], response.get("unverified_citations") or [])
    record = {
        "id": entry["id"],
        "category": entry["category"],
        "question": entry["question"],
        "expected": entry.get("expected", ""),
        "refusal_required": entry.get("refusal_required"),
        "answer": answer,
        "verified": bool(response.get("verified", False)),
        "refused": is_insufficient_context(answer),
        "sources_used": list(response.get("sources_used") or []),
        "sources_used_count": len(response.get("sources_used") or []),
        "unverified_citations": counted,
        "echoed_from_question": echoed,
        "cited_via_sources": list(response.get("cited_via_sources") or []),
        "translations": list(response.get("translations") or []),
        "retrieved_cases": retrieved,
    }
    record["passed"], record["fail_reasons"] = judge(entry, record)
    record["passed_strict"], record["fail_reasons_strict"] = judge(entry, record, strict_out_of_scope=True)
    return record


def summarise(records: list[dict[str, Any]], questions: list[dict[str, Any]]) -> dict[str, Any]:
    planned = Counter(q["category"] for q in questions)
    per_category = {}
    for category in CATEGORIES:
        done = [r for r in records if r["category"] == category]
        per_category[category] = {
            "planned": planned.get(category, 0),
            "completed": len(done),
            "passed": sum(r["passed"] for r in done),
            "passed_strict": sum(r.get("passed_strict", r["passed"]) for r in done),
        }
    return {
        "per_category": per_category,
        "completed": len(records),
        "passed": sum(r["passed"] for r in records),
        "passed_strict": sum(r.get("passed_strict", r["passed"]) for r in records),
        "unverified_citations_total": sum(len(r["unverified_citations"]) for r in records),
        "echoed_citations_total": sum(len(r["echoed_from_question"]) for r in records),
        "cited_via_sources_total": sum(len(r["cited_via_sources"]) for r in records),
    }


def _translation_text(translations: list[dict[str, Any]]) -> str:
    if not translations:
        return "none"
    return "; ".join(f"BNS {t['bns']} -> " + (f"IPC {t['ipc']}" if t.get("ipc") else "unmapped")
                     for t in translations)


RULES_NOTE = (
    "the out-of-scope rule was relaxed after the first run (2026-12-01): PASS if refused and no "
    "unverified citations; quoting retrieved cases or cited_via_sources is allowed. The first run "
    "also required no sources_used and no cited_via_sources; that strict result is kept as "
    "\"strict out-of-scope rule\". Also changed after the first run: the qa.py checker skips "
    "markdown labels that only look like party names, and refusal_patterns.py matches "
    "\"no information explaining\"."
)


def _verdict(passed: bool, reasons: list[str]) -> str:
    return "PASS" if passed else "FAIL: " + "; ".join(reasons)


def first_run_digest(report: dict[str, Any]) -> dict[str, Any]:
    """The parts of a previous report shown beside the re-score: summary and per-question verdicts."""
    return {
        "generated_at": report["generated_at"],
        "status": report["status"],
        "summary": report["summary"],
        "results": {
            r["id"]: {"passed": r["passed"], "fail_reasons": r["fail_reasons"], "refused": r["refused"],
                      "unverified_citations": r["unverified_citations"]}
            for r in report["results"]
        },
    }


def _cell(text: Any) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def render_markdown(report: dict[str, Any]) -> str:
    summary = report["summary"]
    lines = [
        "# QA check on corpus v2 (production /ask path)",
        "",
        f"- Run status: **{report['status']}**; generated {report['generated_at']}",
        f"- Model `{report['model']}`; corpus {report['settings']['corpus_version']} "
        f"(headnote {report['settings']['corpus_headnote']}), retriever {report['settings']['retriever']} "
        f"(BM25_MIN_SCORE={report['settings']['bm25_min_score']}), query translation "
        f"{'on' if report['settings']['query_translation'] else 'off'}, {report['n_results']} cases, "
        f"context `{report['context_mode']}`",
        f"- Questions completed: {summary['completed']}/{report['questions_selected']}; "
        f"passed: {summary['passed']}/{summary['completed']}",
        f"- Gemini calls this run: {report['gemini_calls_this_run']}; cache hits: {report['cache_hits']}; "
        f"uncached calls remaining: {report['uncached_calls_remaining']}; "
        f"transient retries: {report['transient_retries_total']}",
        f"- Unverified citations (excluding echoed): **{summary['unverified_citations_total']}**; "
        f"echoed from the question: {summary['echoed_citations_total']}; "
        f"cited_via_sources: {summary['cited_via_sources_total']}",
    ]
    if report["error"]:
        error = report["error"]
        lines.append(
            f"- Stopped at {error['question_id']} ({error['kind']} error): `{error['type']}` "
            f"(status {error['status']}): {error['message']}"
        )
    first = report.get("first_run")
    lines += [
        "",
        "Refusal detection: `backend/eval/refusal_patterns.py`. PASS rules are in the docstring of "
        "`backend/eval/evaluate_qa_check_v2.py`.",
        "",
        f"**Rules note:** {RULES_NOTE}",
    ]
    if report.get("cache_only"):
        lines += ["", "This report is a **re-score from the disk cache** (no Gemini calls): the answers "
                      "are the first run's, scored with the current checker, refusal patterns and rules."]
    if first:
        lines += ["", f"First run: generated {first['generated_at']}, status {first['status']}; "
                      f"unverified citations {first['summary']['unverified_citations_total']} "
                      f"(now {summary['unverified_citations_total']})."]
    lines += [
        "",
        "## Pass rate per category",
        "",
        "| Category | Planned | Completed | First run (strict rules, old checker) "
        "| Re-scored, strict out-of-scope rule | Re-scored (relaxed out-of-scope rule) |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    first_cats = first["summary"]["per_category"] if first else {}
    for category, row in summary["per_category"].items():
        first_cell = (f"{first_cats[category]['passed']}/{first_cats[category]['completed']}"
                      if category in first_cats else "n/a")
        lines.append(f"| {category} | {row['planned']} | {row['completed']} | {first_cell} "
                     f"| {row['passed_strict']}/{row['completed']} | {row['passed']}/{row['completed']} |")
    first_all = f"{first['summary']['passed']}/{first['summary']['completed']}" if first else "n/a"
    lines.append(f"| all | {report['questions_selected']} | {summary['completed']} | {first_all} "
                 f"| {summary['passed_strict']}/{summary['completed']} | {summary['passed']}/{summary['completed']} |")
    lines += [
        "",
        "## Per question",
        "",
        "| ID | Category | First run | Re-scored, strict OOS | Re-scored | Refused | Verified | Sources used "
        "| Unverified | Echoed | Via sources | Translations |",
        "| --- | --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- |",
    ]
    first_results = first["results"] if first else {}
    for r in report["results"]:
        prior = first_results.get(r["id"])
        lines.append(
            f"| {r['id']} | {r['category']} "
            f"| {_cell(_verdict(prior['passed'], prior['fail_reasons']) if prior else 'n/a')} "
            f"| {_cell(_verdict(r['passed_strict'], r['fail_reasons_strict']))} "
            f"| {_cell(_verdict(r['passed'], r['fail_reasons']))} | {r['refused']} | {r['verified']} "
            f"| {r['sources_used_count']} | {len(r['unverified_citations'])} | {len(r['echoed_from_question'])} "
            f"| {len(r['cited_via_sources'])} | {_cell(_translation_text(r['translations']))} |"
        )
    lines += ["", "## Answers", ""]
    for r in report["results"]:
        lines += [f"### {r['id']} ({r['category']}): {r['question']}", ""]
        lines.append(f"- Result: {_verdict(r['passed'], r['fail_reasons'])}")
        if r["passed_strict"] != r["passed"]:
            lines.append(f"- Strict out-of-scope rule: {_verdict(r['passed_strict'], r['fail_reasons_strict'])}")
        prior = first_results.get(r["id"])
        if prior:
            lines.append(f"- First run: {_verdict(prior['passed'], prior['fail_reasons'])}")
        lines.append(f"- Translations: {_translation_text(r['translations'])}")
        lines.append(f"- Sources used: {', '.join(r['sources_used']) or 'none'}")
        retrieved = ", ".join(f"{c['case_name']} ({c['score']})" for c in r["retrieved_cases"]) or "none"
        lines.append(f"- Retrieved (BM25 score): {retrieved}")
        for label, key in (("Unverified citation", "unverified_citations"),
                           ("Echoed from question", "echoed_from_question")):
            for item in r[key]:
                lines.append(f"- {label}: `{item['citation']}`; sentence: \"{item['sentence']}\"")
        for citation in r["cited_via_sources"]:
            lines.append(f"- Cited via sources: `{citation}`")
        lines.append("")
        lines += [f"> {line}" if line else ">" for line in r["answer"].splitlines()] or ["> (empty)"]
        lines.append("")
    return "\n".join(lines)


# ------------------------------------------------------------------ the run

def check_app_defaults(settings: Any) -> None:
    wrong = {name: getattr(settings, name) for name, value in APP_DEFAULTS.items()
             if getattr(settings, name) != value}
    if wrong:
        raise RuntimeError(f"not the app defaults {APP_DEFAULTS}: got {wrong}. "
                           "Unset RETRIEVER/CORPUS_VERSION/CORPUS_HEADNOTE/QUERY_TRANSLATION.")


def _ask(hooks: _Hooks, question: str) -> dict[str, Any]:
    hooks.reset()
    return qa.ask_question(question, n_results=N_RESULTS, context_mode=CONTEXT_MODE)


def run(
    questions: list[dict[str, Any]],
    *,
    dry_run: bool = False,
    cache_only: bool = False,
    first_run: dict[str, Any] | None = None,
    delay_seconds: float = DEFAULT_DELAY_SECONDS,
    backoff_seconds: float = DEFAULT_BACKOFF_SECONDS,
    max_transient_retries: int = DEFAULT_MAX_TRANSIENT_RETRIES,
    cache_dir: Path = qa_cache.CACHE_DIR,
    out_dir: Path = DEFAULT_OUT_DIR,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    out: Callable[[str], None] = print,
) -> dict[str, Any]:
    validate_questions(questions)
    settings = config.SETTINGS
    check_app_defaults(settings)

    # Pass 1: build the exact production prompts and count cache misses; never calls Gemini.
    misses: set[str] = set()
    current = [""]

    def probe(prompt: str):
        cached = qa_cache.read_cached_answer(qa_cache.cache_key(qa.MODEL_NAME, prompt), cache_dir)
        if cached is None:
            misses.add(current[0])
            return SimpleNamespace(text="")
        return SimpleNamespace(text=cached)

    no_context = 0
    with _Hooks(probe) as hooks:
        for entry in questions:
            current[0] = entry["id"]
            response = _ask(hooks, entry["question"])
            state = ("no retrieved cases (no Gemini call)" if hooks.last_key is None
                     else "uncached" if entry["id"] in misses else "cached")
            no_context += hooks.last_key is None
            out(f"{entry['id']} [{entry['category']}]: {state}; translations: "
                f"{_translation_text(response.get('translations') or [])}")
    uncached_before = len(misses)
    out(f"Uncached Gemini calls needed: {uncached_before} of {len(questions)} questions "
        f"(cached: {len(questions) - uncached_before - no_context}, no retrieved cases: {no_context})")
    if dry_run:
        out("Dry run: no Gemini calls made, no files written.")
        return {"status": "dry_run", "uncached_calls_before_run": uncached_before}
    if cache_only and uncached_before:
        raise RuntimeError(f"--cache-only: {uncached_before} prompt(s) uncached "
                           f"({', '.join(sorted(misses))}); no Gemini call made, no files written.")

    # Pass 2: the real run (or the cache-only re-score).
    stats = {"gemini_calls": 0, "cache_hits": 0, "transient_retries": 0}
    label = [""]
    if cache_only:
        def cached_gemini(prompt: str):
            cached = qa_cache.read_cached_answer(qa_cache.cache_key(qa.MODEL_NAME, prompt), cache_dir)
            if cached is None:  # cannot happen after the check above; never fall through to Gemini
                raise RuntimeError(f"{label[0]}: uncached prompt in --cache-only mode")
            stats["cache_hits"] += 1
            return SimpleNamespace(text=cached)
    else:
        cached_gemini = make_cached_gemini(
            stats, label, delay_seconds=delay_seconds, backoff_seconds=backoff_seconds,
            max_transient_retries=max_transient_retries, cache_dir=cache_dir,
            sleep=sleep, clock=clock, out=out,
        )
    records: list[dict[str, Any]] = []
    status = "complete"
    error_info: dict[str, Any] | None = None
    with _Hooks(cached_gemini) as hooks:
        for entry in questions:
            label[0] = entry["id"]
            try:
                response = _ask(hooks, entry["question"])
            except Exception as error:
                error_info = qa_cache.describe_error(error)
                error_info["kind"] = classify_error(error)
                error_info["question_id"] = entry["id"]
                status = "quota_exhausted" if error_info["kind"] == "quota" else "stopped_on_error"
                out(f"{entry['id']}: stopped ({status}): {error_info['type']}: {error_info['message']}")
                break
            record = build_record(entry, response, _retrieved(hooks.last_chunks))
            record["cache_key"] = hooks.last_key
            records.append(record)
            out(f"{entry['id']}: {'PASS' if record['passed'] else 'FAIL ' + str(record['fail_reasons'])} "
                f"refused={record['refused']} sources_used={record['sources_used_count']} "
                f"unverified={len(record['unverified_citations'])} echoed={len(record['echoed_from_question'])}")

    report = {
        "status": status,
        "error": error_info,
        "model": qa.MODEL_NAME,
        "settings": {
            "retriever": settings.retriever,
            "bm25_min_score": settings.bm25_min_score,
            "corpus_version": settings.corpus_version,
            "corpus_headnote": settings.corpus_headnote,
            "query_translation": settings.query_translation,
        },
        "n_results": N_RESULTS,
        "context_mode": CONTEXT_MODE,
        "questions_selected": len(questions),
        "uncached_calls_before_run": uncached_before,
        "gemini_calls_this_run": stats["gemini_calls"],
        "cache_hits": stats["cache_hits"],
        "transient_retries_total": stats["transient_retries"],
        "uncached_calls_remaining": uncached_before - stats["gemini_calls"],
        "request_timeout_seconds": REQUEST_TIMEOUT_MS / 1000,
        "delay_seconds": delay_seconds,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "cache_only": cache_only,
        "rules_note": RULES_NOTE,
        "summary": summarise(records, questions),
        "first_run": first_run,
        "results": records,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path, md_path = out_dir / JSON_NAME, out_dir / MD_NAME
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(report), encoding="utf-8")
    out(f"Status: {status}; passed {report['summary']['passed']}/{len(records)} "
        f"(strict out-of-scope rule: {report['summary']['passed_strict']}/{len(records)}"
        + (f"; first run: {first_run['summary']['passed']}/{first_run['summary']['completed']}" if first_run else "")
        + f"); unverified citations: {report['summary']['unverified_citations_total']}; "
        f"Gemini calls this run: {stats['gemini_calls']}; uncached remaining: {report['uncached_calls_remaining']}")
    out(f"Results: {json_path}")
    out(f"Summary: {md_path}")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="count uncached calls, then stop")
    parser.add_argument("--cache-only", action="store_true",
                        help="re-score from the disk cache; stop before any Gemini call if a prompt is uncached")
    parser.add_argument("--first-run", type=Path, default=None,
                        help=f"previous report to show beside this one (default: <out-dir>/{FIRST_RUN_NAME} if present)")
    parser.add_argument("--questions", type=Path, default=QUESTIONS_PATH, help="questions JSON file")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR,
                        help=f"where to write {JSON_NAME} and {MD_NAME} (default: {DEFAULT_OUT_DIR})")
    parser.add_argument("--delay-seconds", type=float, default=DEFAULT_DELAY_SECONDS,
                        help=f"pause between uncached Gemini calls (default: {DEFAULT_DELAY_SECONDS:g})")
    parser.add_argument("--backoff-seconds", type=float, default=DEFAULT_BACKOFF_SECONDS,
                        help=f"wait before retrying a 503/504/timeout (default: {DEFAULT_BACKOFF_SECONDS:g})")
    parser.add_argument("--max-transient-retries", type=int, default=DEFAULT_MAX_TRANSIENT_RETRIES,
                        help=f"retries per call for 503/504/timeout (default: {DEFAULT_MAX_TRANSIENT_RETRIES})")
    args = parser.parse_args(argv)
    for name in ("delay_seconds", "backoff_seconds", "max_transient_retries"):
        if getattr(args, name) < 0:
            parser.error(f"--{name.replace('_', '-')} must be non-negative")
    questions = json.loads(args.questions.read_text(encoding="utf-8"))
    first_run_path = args.first_run or args.out_dir / FIRST_RUN_NAME
    first_run = None
    if first_run_path.is_file():
        first_run = first_run_digest(json.loads(first_run_path.read_text(encoding="utf-8")))
    elif args.first_run:
        parser.error(f"--first-run file not found: {args.first_run}")
    try:
        report = run(
            questions,
            dry_run=args.dry_run,
            cache_only=args.cache_only,
            first_run=first_run,
            delay_seconds=args.delay_seconds,
            backoff_seconds=args.backoff_seconds,
            max_transient_retries=args.max_transient_retries,
            out_dir=args.out_dir,
        )
    except (RuntimeError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    return {"dry_run": 0, "complete": 0, "quota_exhausted": 3}.get(report["status"], 1)


if __name__ == "__main__":
    sys.exit(main())
