"""Claim-level support for /ask answers (feat/claim-support).

Computed AFTER the answer, from the answer text and the passages the answer was built from (the
chunks ask_question() sent to Gemini). No Gemini call, no model, deterministic. Nothing here changes
retrieval, the prompt, the citation checker or answer-cache keys; the citation helpers of qa.py are
only called, never changed.

1. split_claims(): the answer becomes claims (sentences with their citation markers attached), each
   with start/end offsets into the answer text. Headings and bold labels alone on a line are not claims.
2. score_claims(): each claim is scored against passages by word coverage: the share of the claim's
   content words (citations and markdown removed, stopwords dropped, words cut to 6 characters) found
   in the best window of a passage. A claim that cites retrieved cases is scored against each cited
   case's passage and takes the weakest link; an uncited claim takes the best of all passages.
   Labels: supported / weak / unsupported / no-source (an uncited general statement: framing,
   disclaimer, decline, question, or fewer than 4 content words).
3. "Reported from another case": a cited link scoring at least weak is labelled weak (and keeps
   attributed_to) when the best-matching passage text credits the point to a different named case ("ruled in Bachan Singh
   that ..."). This rule was written after seeing one QA check v2 answer (B1: "rarest of rare" cited
   to Mithu, whose passage only reports Bachan Singh's ruling); evaluate_claim_support.py prints
   every claim where it fires.

Thresholds are frozen from backend/eval/calibrate_claim_support.py (corpus headnotes only, never the
QA test answers); its numbers are committed in backend/eval/results/claim_support_calibration.json.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

import qa
from bm25_search import TOKEN_PATTERN
from eval.refusal_patterns import is_insufficient_context
from explainability import STOPWORDS

METHOD = "lexical-v1"

# Frozen from calibrate_claim_support.py (see the module docstring); a test checks they match the
# committed calibration file.
SUPPORTED_MIN = 0.86
WEAK_MIN = 0.58

STEM_CHARS = 6
MIN_WINDOW_TOKENS = 30
EXCERPT_MAX_CHARS = 400
MIN_CLAIM_TOKENS = 3       # shorter fragments are merged into a neighbouring sentence
GENERAL_MAX_TOKENS = 3     # an uncited claim with at most this many content words is general
EXTRA_STOPWORDS = {"context", "provided", "source", "sources", "per", "also", "may", "would", "shall",
                   "will", "said", "one", "two", "upon", "thus", "therefore", "hence", "however"}
LABEL_ORDER = ("supported", "weak", "unsupported")  # strongest to weakest, for the weakest link
LABELS = ("supported", "weak", "unsupported", "no-source")

# --- Claim splitting ---------------------------------------------------------------------------

ABBREVIATIONS = {
    "s", "ss", "sec", "secs", "art", "arts", "cl", "no", "nos", "v", "vs", "smt", "shri", "sri", "km",
    "mr", "mrs", "ms", "dr", "j", "jj", "cj", "ors", "anr", "ltd", "co", "viz", "i.e", "e.g", "etc",
    "cf", "p", "pp", "para", "paras", "ex", "hon'ble", "honble", "sh", "st", "govt", "dept", "u/s",
}
_HEADING = re.compile(r"\s*#{1,6}\s")
_RULE = re.compile(r"\s*(?:[-*_]\s*){3,}\s*$")
_TABLE_SEP = re.compile(r"\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?\s*$")
_LABEL_ONLY = re.compile(r"\s*(?:[*+-]\s+|\d+[.)]\s+)?(\*\*|__)(?P<body>[^*_\n]+?)\1\s*(?P<colon>:)?\s*$")
_LIST_MARKER = re.compile(r"\s*(?:>\s*)*(?:[*+-]|\d{1,3}[.)])\s+")
_QUOTE_MARKER = re.compile(r"\s*(?:>\s*)+")
_OPENERS = {"(": ")", "[": "]"}
_SENTENCE_START = re.compile(r"""[A-Z"'“‘*(\[`_]""")


def _is_terminator(text: str, i: int, start: int) -> bool:
    """Whether text[i] (one of . ! ?) ends a sentence: followed by whitespace and a capital (or quote,
    bracket, markdown), and for '.', not after an abbreviation, an initial or a dotted token."""
    j = i + 1
    while j < len(text) and text[j] in "\"'”’*_":
        j += 1
    if j < len(text) and not text[j].isspace():
        return False
    k = j
    while k < len(text) and text[k] in " \t":
        k += 1
    if k < len(text) and text[k] != "\n" and not _SENTENCE_START.match(text[k]):
        return False
    if text[i] != ".":
        return True
    word = re.search(r"[\w.'’/]*$", text[start:i]).group()
    if not word:
        return True
    if "." in word.strip("."):                     # S.C.R, U.P, i.e
        return False
    if len(word) == 1 and word.isalpha():          # initials: K. M. Nanavati
        return False
    return word.lower() not in ABBREVIATIONS


def _sentences(text: str, start: int, end: int) -> list[tuple[int, int]]:
    """Sentence spans in text[start:end], never split inside (...), [...] or `code`."""
    spans, depth, closers, in_code, s = [], 0, [], False, start
    i = start
    while i < end:
        char = text[i]
        if char == "`":
            in_code = not in_code
        elif not in_code:
            if char in _OPENERS:
                closers.append(_OPENERS[char])
                depth += 1
            elif closers and char == closers[-1]:
                closers.pop()
                depth -= 1
            elif depth == 0 and char in ".!?" and _is_terminator(text, i, s):
                j = i + 1
                while j < end and text[j] in "\"'”’*_":
                    j += 1
                spans.append((s, j))
                while j < end and text[j].isspace():
                    j += 1
                s = i = j
                continue
        i += 1
    if s < end:
        spans.append((s, end))
    return [(a, b) for a, b in (_trim(text, a, b) for a, b in spans) if b > a]


def _trim(text: str, a: int, b: int) -> tuple[int, int]:
    while a < b and text[a].isspace():
        a += 1
    while b > a and text[b - 1].isspace():
        b -= 1
    return a, b


def _is_label_only(line: str) -> bool:
    match = _LABEL_ONLY.fullmatch(line.rstrip("\n"))
    return bool(match) and (match.group("colon") is not None or match.group("body").rstrip().endswith(":"))


def split_claims(answer: str) -> list[dict[str, Any]]:
    """Claims in text order: {index, start, end, text}; answer[start:end] == text."""
    spans: list[tuple[int, int]] = []
    pos = 0
    for line in answer.splitlines(keepends=True):
        line_start, pos = pos, pos + len(line)
        body = line.rstrip("\r\n")
        if not body.strip() or _HEADING.match(body) or _RULE.match(body) or _TABLE_SEP.match(body):
            continue
        if _is_label_only(body):
            continue
        marker = _LIST_MARKER.match(body) or _QUOTE_MARKER.match(body)
        offset = marker.end() if marker else 0
        a, b = _trim(answer, line_start + offset, line_start + len(body))
        line_spans = _sentences(answer, a, b)
        spans.extend(_merge_short(answer, line_spans))
    return [{"index": i, "start": a, "end": b, "text": answer[a:b]} for i, (a, b) in enumerate(spans)]


def _merge_short(answer: str, spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Fragments with fewer than MIN_CLAIM_TOKENS content words (a citation-only tail such as
    '(Case: X).', a lone 'Held:') join the sentence before them, or the next one if first."""
    merged: list[list[int]] = []
    carry: int | None = None
    for a, b in spans:
        if carry is not None:
            a, carry = carry, None
        short = len(content_tokens(_strip_citations(answer[a:b]))) < MIN_CLAIM_TOKENS
        if short and merged:
            merged[-1][1] = b
        elif short:
            carry = a
        else:
            merged.append([a, b])
    if carry is not None:
        if merged:
            merged[-1][1] = spans[-1][1]
        else:
            merged.append([carry, spans[-1][1]])
    return [(a, b) for a, b in merged]


# --- Scoring -----------------------------------------------------------------------------------

def _stem(token: str) -> str:
    return token[:STEM_CHARS]


def content_tokens(text: str) -> list[str]:
    return [_stem(t) for t in TOKEN_PATTERN.findall(text.lower())
            if len(t) > 1 and t not in STOPWORDS and t not in EXTRA_STOPWORDS]


def _positioned_tokens(text: str) -> list[tuple[str, int, int]]:
    lower = text.lower()
    return [(_stem(m.group()), m.start(), m.end()) for m in TOKEN_PATTERN.finditer(lower)
            if len(m.group()) > 1 and m.group() not in STOPWORDS and m.group() not in EXTRA_STOPWORDS]


_MARKDOWN = re.compile(r"[*_`#>|]+")


_LEADING_LABEL = re.compile(r"^\s*(\*\*|__)[^*_\n]{1,120}?(?::\1|\1\s*:)\s*")


_CASE_GROUP = re.compile(r"\(\s*(?:Cases?|See)\s*:[^()]*\)")
_CODE_SPAN = re.compile(r"`[^`\n]+`")


def _strip_citations(text: str, case_names: tuple[str, ...] | list[str] = ()) -> str:
    """The claim without a leading bold label ('**Held:**'), its citations (exact retrieved case
    names, '(Case: ...)' groups, code spans holding a citation, citation strings), 'Case:' tags and
    markdown, for scoring."""
    cut = _LEADING_LABEL.sub(" ", text)
    for name in sorted(case_names, key=len, reverse=True):
        cut = cut.replace(name, " ")
    cut = _CASE_GROUP.sub(" ", cut)
    cut = _CODE_SPAN.sub(lambda m: " " if qa._citation_mentions(m.group()) else m.group(), cut)
    # Every occurrence of each citation (the checker's list keeps only the first of each key).
    for mention_text in sorted({m["text"] for m in qa._citation_mentions(cut)}, key=len, reverse=True):
        cut = cut.replace(mention_text, " ")
    for match in list(qa.SCR_PATTERN.finditer(cut)):
        cut = cut.replace(match.group(), " ")
    cut = re.sub(r"\bCases?\s*:", " ", cut)
    return _MARKDOWN.sub(" ", cut)


def best_window(claim_tokens: list[str], passage: str, tokens: list[tuple[str, int, int]] | None = None) -> dict[str, Any]:
    """Coverage of the claim's distinct content words by the best window of the passage
    (window = max(MIN_WINDOW_TOKENS, 2 x claim words) content tokens), with the window's char span.
    tokens: the passage's _positioned_tokens(), if already computed."""
    wanted = set(claim_tokens)
    tokens = _positioned_tokens(passage) if tokens is None else tokens
    if not wanted or not tokens:
        return {"score": 0.0, "start": 0, "end": 0}
    size = max(MIN_WINDOW_TOKENS, 2 * len(wanted))
    counts: Counter = Counter()
    hit = 0
    best = (-1, 0)
    for i, (token, _s, _e) in enumerate(tokens):
        if token in wanted:
            counts[token] += 1
            hit += counts[token] == 1
        if i >= size:
            old = tokens[i - size][0]
            if old in wanted:
                counts[old] -= 1
                hit -= counts[old] == 0
        if hit > best[0]:
            best = (hit, max(0, i - size + 1))
    first = best[1]
    last = min(len(tokens), first + size) - 1
    return {"score": round(best[0] / len(wanted), 4), "start": tokens[first][1], "end": tokens[last][2]}


def _label(score: float) -> str:
    if score >= SUPPORTED_MIN:
        return "supported"
    if score >= WEAK_MIN:
        return "weak"
    return "unsupported"


def _sentence_bounds(text: str, start: int, end: int) -> tuple[int, int]:
    left = max(text.rfind(". ", 0, start), text.rfind("\n", 0, start))
    left = 0 if left < 0 else left + 1
    right_candidates = [p for p in (text.find(". ", end), text.find("\n", end)) if p >= 0]
    right = min(right_candidates) + 1 if right_candidates else len(text)
    return left, right


def _excerpt(text: str, start: int, end: int) -> str:
    left, right = _sentence_bounds(text, start, end)
    if right - left > EXCERPT_MAX_CHARS:
        middle = (start + end) // 2
        left = max(left, middle - EXCERPT_MAX_CHARS // 2)
        right = min(right, left + EXCERPT_MAX_CHARS)
    excerpt = " ".join(text[left:right].split())
    prefix = "…" if left > 0 else ""
    suffix = "…" if right < len(text) else ""
    return f"{prefix}{excerpt}{suffix}"


# "ruled in Bachan Singh that", "as held in Mithu v. State of Punjab", "In Bachan Singh's case this Court held".
_NAME = r"[A-Z][\w'’.&-]*(?:\s+(?:v\.?|vs\.?|versus|of|&|[A-Z][\w'’.&-]*)){0,6}"
_ATTRIBUTION = [
    re.compile(rf"\b(?:ruled|held|observed|laid\s+down|said|stated|decided|pointed\s+out|opined|declared|"
               rf"explained|reiterated)\s+(?:by\s+this\s+Court\s+)?in\s+(?P<name>{_NAME})"),
    re.compile(rf"\bIn\s+(?P<name>{_NAME})\s*(?:\([^)]{{0,40}}\))?\s*,?\s*(?:this|the)\s+(?:Court|"
               rf"Constitution\s+Bench|Bench)\s+(?:has\s+)?(?:held|ruled|observed|laid\s+down)"),
]
_NOT_A_CASE = {"this", "the", "that", "these", "those", "para", "paragraph", "section", "sections", "article",
               "chapter", "part", "clause", "exception", "explanation", "schedule", "order", "rule", "india",
               "law", "appeal", "criminal", "civil", "it", "such", "his", "her", "their", "our"}


def _clean_name(name: str) -> str:
    name = re.split(r"\s*[(\[]", name)[0]
    name = re.sub(r"['’]s\b", "", name)
    words = name.split()
    while words and words[-1].lower() in {"of", "v", "v.", "vs", "vs.", "versus", "&", "case"}:
        words.pop()
    return " ".join(words).strip(" .,;:")


def _same_case(name: str, case_name: str) -> bool:
    """Whether a name found in a passage refers to the cited case itself (its words all appear
    among the cited case's party words)."""
    name_words = qa._party_words(name).split()
    case_words = set(qa._party_words(case_name).split())
    return bool(name_words) and all(w in case_words for w in name_words[:2])


def reported_from_other_case(passage: str, start: int, end: int, case_name: str) -> str | None:
    """The other case the passage credits for the matched text, or None."""
    left, right = _sentence_bounds(passage, start, end)
    # The attribution phrase usually opens the matched sentence; look a little before it too.
    span = passage[max(0, left - 200): right]
    for pattern in _ATTRIBUTION:
        for match in pattern.finditer(span):
            name = _clean_name(match.group("name"))
            if not name or name.split()[0].lower() in _NOT_A_CASE:
                continue
            if _same_case(name, case_name):
                continue
            return name
    return None


_GENERAL = re.compile(
    r"legal advice|consult (?:a|an|your) (?:lawyer|advocate|legal)|qualified (?:lawyer|advocate)|"
    r"^\W*(?:based on|according to) the (?:provided|given|above) (?:context|sources|judgments)\W*$",
    re.IGNORECASE,
)


def is_general(claim_text: str, tokens: list[str]) -> bool:
    plain = " ".join(_MARKDOWN.sub(" ", claim_text).split())
    return (len(set(tokens)) <= GENERAL_MAX_TOKENS or plain.endswith(":") or plain.endswith("?")
            or bool(_GENERAL.search(plain)) or is_insufficient_context(plain))


def _link(case_name: str, passage: str, tokens: list[str], year: Any, chunk_id: str | None = None) -> dict[str, Any]:
    window = best_window(tokens, passage)
    label = _label(window["score"])
    link = {"case_name": case_name, "year": year, "score": window["score"], "label": label,
            "excerpt": _excerpt(passage, window["start"], window["end"]) if passage else "",
            "attributed_to": None,
            # additive (feat/judgment-reader): the passage's chunk, for "Open at this passage"
            "chunk_id": chunk_id}
    if label in ("supported", "weak"):
        other = reported_from_other_case(passage, window["start"], window["end"], case_name)
        if other:
            link["label"], link["attributed_to"] = "weak", other
    return link


def _cited(claim_text: str, sources: list[tuple[str, dict]], texts: dict[str, str]) -> tuple[list[str], bool]:
    """(retrieved cases the claim cites, whether it also cites something not among them). A precedent
    quoted in a retrieved judgment counts as citing that judgment, as the checker's via_sources."""
    cited, other = [], False
    for mention in qa._citation_mentions(claim_text):
        name = next((n for n, keys in sources if qa._matches_source(mention, keys)), None)
        if name:
            cited.append(name)
            continue
        quoting = [n for n, t in texts.items() if qa._in_source_text(mention, [t])]
        if quoting:
            cited.extend(quoting)
        else:
            other = True
    return list(dict.fromkeys(cited)), other


def score_claims(answer: str, chunks: list[dict[str, Any]], years: dict[str, Any] | None = None) -> dict[str, Any]:
    """The claim_support field of an /ask response."""
    years = years or {}
    texts: dict[str, str] = {}
    chunk_ids: dict[str, str | None] = {}
    for chunk in chunks:
        name = chunk.get("case_name")
        if name and name not in texts:
            texts[name] = chunk.get("chunk_text") or chunk.get("snippet") or ""
            chunk_ids[name] = chunk.get("chunk_id")
    chunk_years = {c.get("case_name"): c.get("year") for c in chunks}
    sources = [(name, qa._source_keys(name)) for name in texts]
    claims = []
    for claim in split_claims(answer):
        tokens = content_tokens(_strip_citations(claim["text"], tuple(texts)))
        cited, other = _cited(claim["text"], sources, texts)
        links = [_link(n, texts[n], tokens, years.get(n, chunk_years.get(n)), chunk_ids.get(n)) for n in cited]
        if cited:
            weakest = max(links, key=lambda l: LABEL_ORDER.index(l["label"]))
            label = weakest["label"]
            reason = ("reported_from_other_case" if weakest["attributed_to"] else
                      {"supported": "cited_passage", "weak": "partial_overlap", "unsupported": "no_overlap"}[label])
            evidence, score = links, weakest["score"]
        else:
            all_links = [_link(n, t, tokens, years.get(n, chunk_years.get(n)), chunk_ids.get(n))
                         for n, t in texts.items()]
            for l in all_links:  # the attribution rule is for cited links only
                if l["attributed_to"]:
                    l["label"], l["attributed_to"] = _label(l["score"]), None
            best = max(all_links, key=lambda l: l["score"]) if all_links else None
            score = best["score"] if best else 0.0
            evidence = [best] if best else []
            if other:
                label = "weak" if score >= WEAK_MIN else "unsupported"
                reason = "cited_case_not_in_sources"
            elif score >= SUPPORTED_MIN:
                label, reason = "supported", "uncited_passage"
            elif is_general(claim["text"], tokens):
                label, reason, evidence = "no-source", "general", []
            elif score >= WEAK_MIN:
                label, reason = "weak", "partial_overlap"
            else:
                label, reason = "unsupported", "no_overlap"
        claims.append({**claim, "label": label, "reason": reason, "score": score, "cited_cases": cited,
                       "evidence": evidence})
    counts = Counter(c["label"] for c in claims)
    summary = {"supported": counts["supported"], "weak": counts["weak"], "unsupported": counts["unsupported"],
               "no_source": counts["no-source"],
               "checked": counts["supported"] + counts["weak"] + counts["unsupported"]}
    return {"method": METHOD, "thresholds": {"supported": SUPPORTED_MIN, "weak": WEAK_MIN},
            "summary": summary, "claims": claims}


def empty() -> dict[str, Any]:
    return {"method": METHOD, "thresholds": {"supported": SUPPORTED_MIN, "weak": WEAK_MIN},
            "summary": {"supported": 0, "weak": 0, "unsupported": 0, "no_source": 0, "checked": 0},
            "claims": []}
