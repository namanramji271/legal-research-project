"""GET /landing/showcase: the real data the public landing page shows before sign-in.

Read-only and fixed: it takes no parameters, so it only ever runs the queries below.

- translation: the top 5 cases for "Section 103 BNS" with BNS -> IPC translation off and on
  (production retrieval: retrieve_cases, label_by_score, matched terms, BNS badges).
- search_row: the first result for "BNS 103 sudden fight" (the Search feature card).
- answers: QA check v2 questions T1 (trap) and B1 (BNS), replayed exactly as that evaluation asked
  them (qa.ask_question defaults: persona None, 5 cases, full context, no history), answered ONLY
  from the app answer cache (backend/cache/answers/). Gemini is never called: a cache miss gives
  null for that question, and the page falls back to the recorded counts in frontend evidence.js.

The result is computed once per process (lru_cache).
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter

import answer_cache
import config
import gemini
import qa
from eval.refusal_patterns import is_insufficient_context
from decision_year import with_decision_year
from explainability import compute_match_explanation, label_by_score
from mapping import bns_equivalents
from query_translation import prompt_note, translate_query
from search import retrieve_cases

router = APIRouter()

TRANSLATION_QUERY = "Section 103 BNS"
SEARCH_ROW_QUERY = "BNS 103 sudden fight"
N_CASES = 5
QA_QUESTIONS_FILE = Path(__file__).resolve().parent / "eval" / "test_qa_questions_v2.json"
QA_IDS = ("T1", "B1")
# Same arguments as eval/evaluate_qa_check_v2.py: qa.ask_question(question, n_results=5,
# context_mode="full"), so the cache keys are the ones that evaluation wrote.
QA_N_RESULTS = 5
QA_CONTEXT_MODE = "full"
_RESULT_KEYS = ("case_name", "court", "year", "ipc_sections", "snippet", "relevance_label",
                "matched_terms", "bns_equivalents")


def _results(query: str, translate: bool, n_cases: int = N_CASES) -> list[dict[str, Any]]:
    retrieval_query = translate_query(query)[0] if translate else query
    results = retrieve_cases(retrieval_query, n_cases)
    label_by_score(results, scored=config.SETTINGS.retriever == "bm25")
    out = []
    for result in results:
        result["matched_terms"] = compute_match_explanation(
            query=retrieval_query, case_name=result.get("case_name", ""),
            snippet=result.get("chunk_text") or result.get("snippet", ""),
            dense_case_names=[], bm25_case_names=[])["matched_terms"]
        result["bns_equivalents"] = bns_equivalents(result.get("ipc_sections") or [])
        out.append({key: result.get(key) for key in _RESULT_KEYS})
    return with_decision_year(out)


def qa_questions() -> dict[str, str]:
    with QA_QUESTIONS_FILE.open(encoding="utf-8") as handle:
        data = json.load(handle)
    entries = data if isinstance(data, list) else data["questions"]
    return {e["id"]: e["question"] for e in entries if e["id"] in QA_IDS}


def qa_prompt(question: str) -> tuple[str | None, list[dict[str, Any]]]:
    """The exact prompt qa.ask_question() sends for this question with the QA check v2 arguments
    (None when retrieval finds nothing), and the retrieved chunks."""
    retrieval_query, translations = translate_query(question)
    chunks = retrieve_cases(retrieval_query, n_cases=QA_N_RESULTS)
    if not chunks:
        return None, chunks
    prompt = qa.build_prompt(question, chunks, context_mode=QA_CONTEXT_MODE,
                             translation_note=prompt_note(translations))
    return prompt, chunks


def cache_key_for(question: str) -> str | None:
    prompt, _ = qa_prompt(question)
    return gemini.cache_key(prompt, qa.MODEL_NAME) if prompt else None


def cached_answer(qa_id: str, question: str) -> dict[str, Any] | None:
    """The cached answer with its citation check, or None on a cache miss. Never calls Gemini."""
    prompt, chunks = qa_prompt(question)
    if prompt is None:
        return None
    entry = answer_cache.read_cached_entry(gemini.cache_key(prompt, qa.MODEL_NAME), answer_cache.APP_CACHE_DIR)
    if entry is None:
        return None
    answer = entry["answer"]
    names = [c["case_name"] for c in chunks]
    texts = [c.get("chunk_text") or c.get("snippet", "") for c in chunks]
    citations = qa.classify_citations(answer, names, texts, question=question)
    return {
        "id": qa_id,
        "question": question,
        "answer": answer,
        "refused": is_insufficient_context(answer),
        "verified": not citations["unverified_citations"],
        "sources_used": qa.extract_cited_cases(answer, names),
        "unverified_citations": citations["unverified_citations"],
        "echoed_from_question": citations["echoed_from_question"],
        "cited_via_sources": citations["cited_via_sources"],
        "model": entry.get("model") or qa.MODEL_NAME,
        "cached_at": entry.get("cached_at"),
    }


@lru_cache(maxsize=1)
def showcase() -> dict[str, Any]:
    retrieval_query, translations = translate_query(TRANSLATION_QUERY)
    search_rows = _results(SEARCH_ROW_QUERY, translate=True, n_cases=1)
    questions = qa_questions()
    return {
        "translation": {
            "query": TRANSLATION_QUERY,
            "retrieval_query": retrieval_query,
            "translations": translations,
            "off": _results(TRANSLATION_QUERY, translate=False),
            "on": _results(TRANSLATION_QUERY, translate=True),
        },
        "search_row": {"query": SEARCH_ROW_QUERY, "result": search_rows[0] if search_rows else None},
        "answers": {qa_id: cached_answer(qa_id, questions[qa_id]) for qa_id in QA_IDS},
    }


@router.get("/landing/showcase")
def get_showcase() -> dict[str, Any]:
    return showcase()
