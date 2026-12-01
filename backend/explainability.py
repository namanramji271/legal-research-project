"""Explainability metadata for judgment retrieval results."""

from __future__ import annotations

from typing import Any

from bm25_search import _tokenize

# --- Relevance label ("Strong / Moderate / Weak match") -----------------------------------------
# A UI cue, NOT an evaluated metric: each /search result is labelled by its production BM25 score
# relative to the top result of the same query. The thresholds are a simple, explainable rule
# chosen by hand; they were not fitted on (or validated against) the gold v2 relevance grades,
# which are test data. A ratio says nothing about absolute relevance: the top result of an
# out-of-corpus query is still "Strong match" (there is no absolute floor for now).
STRONG_MATCH_MIN_RATIO = 0.85  # score >= 0.85 x top score -> "Strong match" (the top result always is)
MODERATE_MATCH_MIN_RATIO = 0.60  # score >= 0.60 x top score -> "Moderate match"; below -> "Weak match"
STRONG_MATCH = "Strong match"
MODERATE_MATCH = "Moderate match"
WEAK_MATCH = "Weak match"


def relevance_label(score: float | None, top_score: float | None) -> str:
    """The label for one result from its BM25 score and the query's top BM25 score.

    Without usable scores (a retriever other than BM25, or a non-positive top score) every result
    is "Moderate match": a neutral label rather than an invented ranking signal."""
    if score is None or top_score is None or top_score <= 0:
        return MODERATE_MATCH
    ratio = score / top_score
    if ratio >= STRONG_MATCH_MIN_RATIO:
        return STRONG_MATCH
    if ratio >= MODERATE_MATCH_MIN_RATIO:
        return MODERATE_MATCH
    return WEAK_MATCH


def label_by_score(results: list[dict[str, Any]], scored: bool = True) -> None:
    """Set ``relevance_label`` on each result in place from its ``score`` (BM25) relative to the
    highest score among ``results``; ``scored=False`` (non-BM25 retriever) gives the neutral label."""
    scores = [r.get("score") for r in results if isinstance(r.get("score"), (int, float))]
    top_score = max(scores) if scored and scores else None
    for result in results:
        score = result.get("score") if isinstance(result.get("score"), (int, float)) else None
        result["relevance_label"] = relevance_label(score, top_score)

STOPWORDS = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and",
    "any", "are", "aren't", "as", "at", "be", "because", "been", "before", "being",
    "below", "between", "both", "but", "by", "can", "can't", "cannot", "could",
    "couldn't", "did", "didn't", "do", "does", "doesn't", "doing", "don't", "down",
    "during", "each", "few", "for", "from", "further", "had", "hadn't", "has",
    "hasn't", "have", "haven't", "having", "he", "her", "here", "hers", "herself",
    "him", "himself", "his", "how", "i", "if", "in", "into", "is", "isn't", "it",
    "its", "itself", "me", "more", "most", "must", "my", "myself", "no", "nor",
    "not", "of", "off", "on", "once", "only", "or", "other", "ought", "our",
    "ours", "ourselves", "out", "over", "own", "same", "she", "should", "shouldn't",
    "so", "some", "such", "than", "that", "the", "their", "theirs", "them",
    "themselves", "then", "there", "these", "they", "this", "those", "through",
    "to", "too", "under", "until", "up", "very", "was", "wasn't", "we", "were",
    "weren't", "what", "when", "where", "which", "while", "who", "whom", "why",
    "with", "won't", "would", "wouldn't", "you", "your", "yours", "yourself",
    "yourselves",
}


def compute_match_explanation(
    query: str,
    case_name: str,
    snippet: str,
    dense_case_names: list[str],
    bm25_case_names: list[str],
) -> dict[str, Any]:
    """Compute the method badge and matched terms for a single case result.

    ``matched_methods`` records which of dense semantic search and BM25 keyword
    search independently surfaced the case ("keyword + semantic" when both).
    It is only the method badge: the relevance label comes from the BM25 score
    (``label_by_score``), not from this agreement.

    ``snippet`` is the text searched for matched terms; /search passes the
    full chunk_text of the result.
    """
    in_dense = case_name in dense_case_names
    in_bm25 = case_name in bm25_case_names

    matched_methods: list[str] = []
    if in_dense:
        matched_methods.append("dense")
    if in_bm25:
        matched_methods.append("bm25")

    # Whole-word matching with BM25's own tokenizer, so badge terms are the
    # query terms BM25 could match in this text (not substrings like "act"
    # inside "fact").
    text_tokens = set(_tokenize(snippet))
    matched_terms: list[str] = []
    seen_terms: set[str] = set()

    for term in _tokenize(query):
        if len(term) <= 1 or term in STOPWORDS:
            continue
        if term not in seen_terms and term in text_tokens:
            seen_terms.add(term)
            matched_terms.append(term)
            if len(matched_terms) == 8:
                break

    return {
        "matched_methods": matched_methods,
        "matched_terms": matched_terms,
    }
