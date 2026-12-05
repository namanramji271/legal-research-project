"""
Citation-backed question answering over the judgment corpus.

Retrieves the best chunk of each top case via the configured retriever
(RETRIEVER in config.py), asks Gemini to
answer strictly from that context, then verifies every case the model
cites actually appears in the retrieved source set before returning the
answer as "verified".

Answers can be served from a disk cache (ANSWER_CACHE in config.py, answer_cache.py) so
questions asked before still answer when Gemini is out of quota or unavailable.
"""
import os
import re
import time

from dotenv import load_dotenv
from fastapi import APIRouter, Depends, HTTPException
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

import config
import gemini
from api_limits import gemini_limits
from auth import CurrentUser, get_current_user
from decision_year import years_by_case
from mapping import bns_equivalents
from judgment_reader import from_other_report
from query_translation import prompt_note, translate_query
from search import retrieve_cases
from eval.refusal_patterns import is_insufficient_context



load_dotenv()

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    raise RuntimeError(
        "GEMINI_API_KEY not found. Add it to backend/.env as "
        "GEMINI_API_KEY=your_key_here"
    )

# If this model name errors out, run list_models() (see bottom of file)
# to see what's currently available on your account/tier and swap it in.
MODEL_NAME = gemini.MODEL_NAME

client = genai.Client(api_key=GEMINI_API_KEY)
router = APIRouter()


# Request bounds (fix/security, audit S2/S3). Over-long input is rejected with a 422, never trimmed,
# so every accepted request builds exactly the prompt (and answer-cache key) it built before.
QUESTION_MAX_CHARS = 2000
HISTORY_ANSWER_MAX_CHARS = 20000
HISTORY_MAX_TURNS_ACCEPTED = 20  # what a request may carry; MAX_HISTORY_TURNS below is what reaches Gemini
N_RESULTS_MAX = 10


class ConversationTurn(BaseModel):
    question: str = Field(max_length=QUESTION_MAX_CHARS)
    answer: str = Field(max_length=HISTORY_ANSWER_MAX_CHARS)


class AskRequest(BaseModel):
    question: str = Field(max_length=QUESTION_MAX_CHARS)
    n_results: int = Field(5, ge=1, le=N_RESULTS_MAX)  # number of cases; one best chunk each
    # Accepted for older clients and ignored: /ask takes the persona from the login token's role.
    persona: str | None = None
    conversation_history: list[ConversationTurn] = Field(default_factory=list, max_length=HISTORY_MAX_TURNS_ACCEPTED)


MAX_HISTORY_TURNS = 5  # cap forwarded to Gemini; older turns stay in the UI only

PERSONA_INSTRUCTIONS = {
    "student": (
        "\n\nAfter answering, add a section titled 'Why this matters:' that "
        "explains the underlying legal principle in plain terms suitable for "
        "someone learning the law for the first time."
    ),
    "public": (
        "\n\nWrite the answer in plain, everyday English suitable for someone "
        "with no legal background. Do not use legal jargon. Do not mention "
        "case names, section numbers, or court names in your answer text "
        "itself - explain the underlying idea in plain terms instead."
    ),
}


def build_prompt(
    question: str,
    chunks: list[dict],
    persona: str | None = None,
    conversation_history: list[ConversationTurn] | None = None,
    context_mode: str = "full",
    translation_note: str = "",
) -> str:
    if context_mode not in {"full", "snippet"}:
        raise ValueError("context_mode must be 'full' or 'snippet'")
    context_blocks = []
    for i, chunk in enumerate(chunks, start=1):
        context_blocks.append(
            f"[Source {i}] Case: {chunk['case_name']} "
            f"({chunk['court']}, {chunk['year']}) — IPC: {chunk['ipc_sections']}\n"
            f"{chunk.get('chunk_text', chunk.get('snippet', '')) if context_mode == 'full' else chunk.get('snippet', '')}"
        )
    context_text = "\n\n".join(context_blocks)

    history_block = ""
    if conversation_history:
        recent_turns = conversation_history[-MAX_HISTORY_TURNS:]
        history_lines = [
            f"Q: {turn.question}\nA: {turn.answer}" for turn in recent_turns
        ]
        history_block = (
            "\n\nPrevious conversation in this session (for context only - "
            "still answer strictly from the Context below, not from memory "
            "of these prior answers):\n" + "\n\n".join(history_lines)
        )

    persona_instructions = PERSONA_INSTRUCTIONS.get(persona, "")
    # One line for BNS -> IPC translations; empty (and the prompt unchanged) when there are none.
    note_block = f"\n\n{translation_note}" if translation_note else ""

    return f"""You are a legal research assistant. Answer the question below
using ONLY the context provided. Every claim you make must be traceable to
one of the sources listed. When you refer to a case, cite it exactly by the
case name shown after "Case:" in its [Source N] line, copied character for
character (including any reporter citation it contains, such as
"[1990] 1 S.C.R. 12"). Do not shorten, paraphrase or reformat case names,
and do not cite any case, citation or reporter reference from memory.

If the context does not contain enough information to answer the question,
say so explicitly rather than guessing or using outside knowledge.{persona_instructions}{note_block}
{history_block}

Context:
{context_text}

Question: {question}

Answer:"""


# --- Citation checking -------------------------------------------------------
# v1 case names are "ILDC case NNNN_N"; v2 case names are "TITLE [YEAR] VOL S.C.R. PAGE"
# (title "X versus Y"). The answer is scanned for every citation-like string: ILDC ids,
# SCR / AIR / SCC reporter citations and "X v. Y" party names. A mention is verified when
# it matches a retrieved source; otherwise it is "cited via sources" when its normalised
# form appears in the retrieved chunk text (a precedent the retrieved judgment quotes),
# "echoed from the question" when the user's current question contains the same citation
# (e.g. a refusal naming the case the user asked about), and unverified otherwise.

ILDC_PATTERN = re.compile(r"ILDC case \d{4}_\d+")
SCR_PATTERN = re.compile(
    r"[\[(]\s*\d{4}\s*[\])]\s*"              # [1990] or (1990)
    r"(?:SUPPL?\.?\s*)?(?:\(?\d{1,2}\)?\s*)?(?:SUPPL?\.?\s*)?"  # SUPP. and/or volume
    r"S\.?\s?C\.?\s?R\.?\s*\d{1,5}\b",        # S.C.R. page
    re.IGNORECASE,
)
AIR_PATTERN = re.compile(r"\bAIR\s+\d{4}\s+(?:S\.?\s?C\.?|[A-Z][A-Za-z]{1,12})\s+\d{1,5}\b")
SCC_PATTERN = re.compile(
    r"(?:\(\d{4}\)|\b\d{4})\s*(?:\(\d{1,2}\)|\d{1,2})?\s*SCC\s*(?:\(Cri\)\s*)?\d{1,5}\b"
)
_NAME_WORD = r"[A-Z][A-Za-z.'&-]*"
# A side never ends on the connector "and": "State of Punjab v. Surjit Singh and another" is
# "State of Punjab v. Surjit Singh" (the lookbehind backtracks off a trailing " and").
_PARTY_SIDE = rf"{_NAME_WORD}(?:\s+(?:of|the|and|&|{_NAME_WORD}))*(?<!\sand)"
PARTY_PATTERN = re.compile(
    rf"(?P<left>{_PARTY_SIDE})\s+(?:versus|Versus|VERSUS|vs\.?|v\.?)(?=\s)\s+(?P<right>{_PARTY_SIDE})"
)
# Markdown labels such as "**Unilateral vs. Mutual Provocation and Blame:**" or
# "### Normal Sentence vs. Exceptional Sentence:" look like party names. A party match is
# skipped when it sits in a colon-terminated label (bold/underscore span whose text ends with
# ":" or is followed by ":", or a "#" heading line ending with ":") AND neither side contains
# a party word. Bold case names ("**Abid v. State of U.P.**") and labels naming a State,
# Union, company etc. are still checked; SCR/AIR/SCC/ILDC detection is unaffected.
_BOLD_SPAN = re.compile(r"(\*\*|__)(?P<body>.+?)\1(?P<after>\s*:)?")
_PARTY_WORDS = {
    "state", "states", "union", "india", "ors", "anr", "others", "another", "govt", "government",
    "commissioner", "collector", "corporation", "company", "co", "ltd", "limited", "bank", "board",
    "municipal", "municipality", "council", "authority", "police", "inspector", "officer",
    "emperor", "king", "crown", "prosecutor", "secretary", "director", "administration", "republic",
}
_TITLE_SPLIT = re.compile(r"\s+(?:versus|vs\.?|v\.)\s+", re.IGNORECASE)
_LEFT_SEPARATOR = re.compile(r"[@/,:&]")
# Capitalised words that start a sentence rather than a party name ("In Abid v. State ...").
_LEADING_FILLER = {
    "in", "see", "as", "also", "cf", "per", "following", "the", "this", "then", "thus", "similarly",
    "likewise", "moreover", "however", "further", "unlike", "like", "compare", "and", "but", "here",
    "there", "where", "when", "while", "since", "because", "although", "applying", "relying",
    "referencing", "citing", "quoting",
}


def normalise_citation(text: str) -> str:
    """Upper case, no brackets or dots, single spaces; 'S.C.R.' -> 'SCR', 'S.C.' -> 'SC',
    'SUPPL.' -> 'SUPP'. '[2002] SUPP. 1 S.C.R. 718' == '(2002) Supp 1 SCR 718'."""
    text = re.sub(r"[\[\]().,]", " ", text.upper())
    text = re.sub(r"\bS\s*C\s*R\b", "SCR", text)
    text = re.sub(r"\bS\s+C\b", "SC", text)
    text = re.sub(r"\bSUPPL?\b", "SUPP", text)
    return " ".join(text.split())


def _party_words(text: str) -> str:
    """Lower-case letters and digits as single-spaced words: 'STATE OF U. P.' -> 'state of u p'."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def _same_party(a: str, b: str) -> bool:
    """Equal, or one is a whole-word prefix of the other ('kehar singh' / 'kehar singh and ors')."""
    return bool(a and b) and (a == b or a.startswith(b + " ") or b.startswith(a + " "))


def _strip_filler(left: str) -> str:
    words = left.split()
    while len(words) > 1 and words[0] in _LEADING_FILLER:
        words.pop(0)
    return " ".join(words)


def _source_keys(case_name: str) -> dict:
    """The keys a source can be cited by: its exact name, its normalised SCR citation and its
    two parties (v2). A v1 name has only the exact name."""
    keys = {"name": case_name, "citation": None, "parties": None}
    match = SCR_PATTERN.search(case_name)
    if match:
        keys["citation"] = normalise_citation(match.group())
        title = case_name[: match.start()].strip()
        sides = _TITLE_SPLIT.split(title, maxsplit=1)
        if len(sides) == 2:
            # The petitioner can be cited by its whole name or by the part after an alias or
            # separator ("RAM @ SHYAM", "M/S. ABC", "X, Y"), since an answer's party pattern stops there.
            forms = [sides[0], re.sub(r"\bM/S\b\.?\s*", "", sides[0], flags=re.IGNORECASE)]
            tails = forms + [m.string[m.end():] for f in forms for m in _LEFT_SEPARATOR.finditer(f)]
            lefts = tuple(dict.fromkeys(p for p in (_strip_filler(_party_words(t)) for t in tails) if p))
            keys["parties"] = (lefts, _party_words(sides[1]))
    return keys


def _has_party_word(text: str) -> bool:
    return any(word in _PARTY_WORDS for word in _party_words(text).split())


def _in_markdown_label(answer_text: str, start: int, end: int) -> bool:
    """Whether [start, end) lies in a colon-terminated bold/underscore span or '#' heading."""
    line_start = answer_text.rfind("\n", 0, start) + 1
    line_end = answer_text.find("\n", end)
    line_end = len(answer_text) if line_end < 0 else line_end
    line = answer_text[line_start:line_end]
    if line.lstrip().startswith("#") and line.rstrip().endswith(":"):
        return True
    for span in _BOLD_SPAN.finditer(line):
        body_start, body_end = line_start + span.start("body"), line_start + span.end("body")
        if body_start <= start and end <= body_end:
            return span.group("body").rstrip().endswith(":") or span.group("after") is not None
    return False


def _is_label_not_party(answer_text: str, match: re.Match) -> bool:
    return (_in_markdown_label(answer_text, match.start(), match.end())
            and not _has_party_word(match.group("left")) and not _has_party_word(match.group("right")))


_NEXT_VERSUS = re.compile(r"\s+(?:versus|Versus|VERSUS|vs\.?|v\.?)(?=\s)")


class _PartyMatch:
    """A party-name match cut short of the source text's end; the same interface as the
    re.Match methods used here (start, end, group)."""

    def __init__(self, text: str, start: int, end: int, left: str, right: str):
        self._text, self._start, self._end = text, start, end
        self._groups = {"left": left, "right": right}

    def start(self) -> int:
        return self._start

    def end(self) -> int:
        return self._end

    def group(self, name: str | int = 0) -> str:
        return self._groups[name] if name in self._groups else self._text[self._start:self._end]


def _party_matches(answer_text: str):
    """PARTY_PATTERN matches, except that two case names joined by "and" are two matches:
    in "A v. B and C v. D" the right side would otherwise run on to "B and C" and leave
    "v. D" without a left side. A right side containing " and " that is directly followed by
    another "v." is cut at its last " and ", and the next match starts after it."""
    pos = 0
    while True:
        match = PARTY_PATTERN.search(answer_text, pos)
        if not match:
            return
        right = match.group("right")
        cut = right.rfind(" and ")
        if cut > 0 and _NEXT_VERSUS.match(answer_text, match.end()):
            end = match.start("right") + cut
            yield _PartyMatch(answer_text, match.start(), end, match.group("left"), right[:cut])
            pos = match.start("right") + cut + len(" and ")
            continue
        yield match
        pos = match.end()


def _citation_mentions(answer_text: str) -> list[dict]:
    """Every citation-like string in the answer, in text order, deduplicated by its key."""
    found = []
    for kind, pattern in (("ildc", ILDC_PATTERN), ("scr", SCR_PATTERN), ("air", AIR_PATTERN),
                          ("scc", SCC_PATTERN)):
        for match in pattern.finditer(answer_text):
            key = match.group() if kind == "ildc" else normalise_citation(match.group())
            found.append({"kind": kind, "start": match.start(), "text": match.group().strip(), "key": key})
    for match in _party_matches(answer_text):
        if _is_label_not_party(answer_text, match):
            continue
        left =_strip_filler(_party_words(match.group("left")))
        right = _party_words(match.group("right"))
        if left and right:
            found.append({"kind": "party", "start": match.start(), "text": match.group().strip(),
                          "key": (left, right), "right_end": match.end()})
    found.sort(key=lambda m: m["start"])
    unique, seen = [], set()
    for mention in found:
        marker = (mention["kind"], mention["key"])
        if marker not in seen:
            seen.add(marker)
            unique.append(mention)
    return unique


def _matches_source(mention: dict, source: dict) -> bool:
    if mention["kind"] == "ildc":
        return mention["key"] == source["name"]
    if mention["kind"] == "scr":
        return mention["key"] == source["citation"]
    if mention["kind"] == "party":
        if source["parties"] is None:
            return False
        lefts, right = source["parties"]
        return (any(_same_party(mention["key"][0], left) for left in lefts)
                and _same_party(mention["key"][1], right))
    return False  # AIR / SCC: sources carry SCR citations only


def _in_source_text(mention: dict, source_texts: list[str]) -> bool:
    """Whether the mention appears in the retrieved chunk text (a precedent the judgment quotes)."""
    if mention["kind"] == "ildc":
        return any(mention["key"] in text for text in source_texts)
    if mention["kind"] == "party":
        left, right = mention["key"]
        right_words = right.split()
        rights = [" ".join(right_words[:n]) for n in range(len(right_words), 0, -1)]
        padded = [f" {_party_words(text)} " for text in source_texts]
        return any(f" {left} {connector} {r} " in text
                   for text in padded for connector in ("v", "vs", "versus") for r in rights)
    needle = f" {mention['key']} "
    return any(needle in f" {normalise_citation(text)} " for text in source_texts)


def _same_mention(a: dict, b: dict) -> bool:
    if a["kind"] != b["kind"]:
        return False
    if a["kind"] == "party":
        return _same_party(a["key"][0], b["key"][0]) and _same_party(a["key"][1], b["key"][1])
    return a["key"] == b["key"]


def is_echoed(citation: str, question: str) -> bool:
    """Whether the citation also appears in the question: parsed with the citation patterns
    above, the same kind with the same normalised key (party names: both sides equal or
    whole-word prefixes, leading filler words dropped)."""
    mentions = _citation_mentions(citation)
    if not mentions:
        return False
    in_question = _citation_mentions(question)
    return any(_same_mention(m, q) for m in mentions for q in in_question)


def classify_citations(
    answer_text: str,
    known_case_names: list[str],
    source_texts: list[str] | None = None,
    question: str | None = None,
) -> dict[str, list[str]]:
    """Split the answer's citation-like strings that match no retrieved source into those that
    appear in the retrieved chunk text ("cited_via_sources"), those echoed from the user's
    current question ("echoed_from_question") and the rest ("unverified_citations"). Mentions
    that match a retrieved source are in no list."""
    sources = [_source_keys(name) for name in dict.fromkeys(known_case_names)]
    texts = [t for t in (source_texts or []) if t]
    unverified, via_sources, echoed = [], [], []
    for mention in _citation_mentions(answer_text):
        if any(_matches_source(mention, s) for s in sources):
            continue
        if _in_source_text(mention, texts):
            via_sources.append(mention["text"])
        elif question and is_echoed(mention["text"], question):
            echoed.append(mention["text"])
        else:
            unverified.append(mention["text"])
    return {"unverified_citations": unverified, "cited_via_sources": via_sources,
            "echoed_from_question": echoed}


def citation_mentions(
    answer_text: str,
    known_case_names: list[str],
    source_texts: list[str] | None = None,
    question: str | None = None,
) -> list[dict]:
    """Each citation-like string in the answer, in text order, with the outcome
    classify_citations() gives it: "source" (matches a retrieved case, named in case_name),
    "via_sources", "echoed" or "unverified". For display (marking citations in the answer
    text); it reads the checker's own steps and decides nothing new."""
    sources = [(name, _source_keys(name)) for name in dict.fromkeys(known_case_names)]
    texts = [t for t in (source_texts or []) if t]
    found = []
    for mention in _citation_mentions(answer_text):
        case_name = next((name for name, keys in sources if _matches_source(mention, keys)), None)
        if case_name:
            status = "source"
        elif _in_source_text(mention, texts):
            status = "via_sources"
        elif question and is_echoed(mention["text"], question):
            status = "echoed"
        else:
            status = "unverified"
        found.append({"text": mention["text"], "status": status, "case_name": case_name,
                      "mark": _mark_text(answer_text, mention, dict(sources).get(case_name))})
    return found


def _mark_text(answer_text: str, mention: dict, source: dict | None) -> str:
    """The part of a mention to underline in the answer: a party name without leading
    sentence words ("In", "See"), and, when it matched a source, without the capitalised words
    that ran on after that source's respondent ("... State of U. P. the Court" -> "... U. P.")."""
    text = mention["text"]
    if mention["kind"] != "party":
        return text
    words = text.split(" ")
    while len(words) > 1 and words[0].lower() in _LEADING_FILLER:
        words.pop(0)
    if source and source.get("parties"):
        wanted = len(source["parties"][1].split())
        split = next((i for i, w in enumerate(words) if re.fullmatch(r"versus|vs\.?|v\.?", w, re.I)), None)
        if split is not None:
            kept, count = words[: split + 1], 0
            for word in words[split + 1:]:
                if count >= wanted:
                    break
                kept.append(word)
                count += len(_party_words(word).split())
            words = kept
    return " ".join(words)


def extract_cited_cases(answer_text: str, known_case_names: list[str]) -> list[str]:
    """Which retrieved cases the answer cites (by exact name, by SCR citation in any common
    format, or by party names), each once, in order of first appearance."""
    mentions = _citation_mentions(answer_text)
    cited: list[tuple[int, str]] = []
    for name in dict.fromkeys(known_case_names):
        source = _source_keys(name)
        positions = [m["start"] for m in mentions if _matches_source(m, source)]
        exact = answer_text.find(name)
        if exact >= 0:
            positions.append(exact)
        if positions:
            cited.append((min(positions), name))
    return [name for _position, name in sorted(cited)]


def find_unverifiable_citations(
    answer_text: str,
    known_case_names: list[str],
    source_texts: list[str] | None = None,
    question: str | None = None,
) -> list[str]:
    """Citation-like strings in the answer (ILDC ids, SCR/AIR/SCC citations, 'X v. Y' party
    names) that match no retrieved source, do not appear in the retrieved chunk text and are
    not echoed from the question."""
    return classify_citations(answer_text, known_case_names, source_texts, question)["unverified_citations"]


# --- Gemini call and answer cache --------------------------------------------------------------
# The cache layer, per-call override and user-facing 503 are shared with the document features
# (gemini.py); the names stay importable from here.
ANSWER_SERVICE_UNAVAILABLE = gemini.ANSWER_SERVICE_UNAVAILABLE
AnswerServiceUnavailable = gemini.AnswerServiceUnavailable
answer_cache_mode = gemini.answer_cache_mode


def _call_gemini_with_retry(prompt: str):
    """The Gemini answer for a prompt, through the answer cache unless ANSWER_CACHE is off.

    Returns an object with .text; a cached answer also has answer_source="cache" and cached_at.
    The eval scripts replace this whole function, so they never touch the app cache."""
    return gemini.cached_generate(prompt, lambda sent: _gemini_generate(sent), model=MODEL_NAME)


def _gemini_generate(prompt: str):
    last_error = None
    for attempt in range(2):
        try:
            return client.models.generate_content(
                model=MODEL_NAME,
                contents=prompt,
                config=types.GenerateContentConfig(temperature=0),
            )
        except Exception as error:
            print(f"DEBUG /ask error (attempt {attempt}): {type(error).__name__}: {error}")
            last_error = error
            time.sleep(2)
    raise AnswerServiceUnavailable() from last_error


def _build_retrieval_query(question: str, conversation_history: list[ConversationTurn] | None) -> str:
    """For vague follow-ups ('give an example', 'why?'), the raw question
    alone often lacks enough legal vocabulary for retrieval to match
    anything. Anchor retrieval with the most recent prior question's text
    too, so follow-ups inherit that topic's search terms. Does not affect
    what's shown to the user or sent to Gemini as 'the question' - only
    what's used to find source chunks. ask_question() then translates
    explicit BNS references in it to IPC (query_translation)."""
    if not conversation_history:
        return question
    last_question = conversation_history[-1].question
    return f"{last_question} {question}"


def ask_question(
    question: str,
    n_results: int = 5,
    persona: str | None = None,
    conversation_history: list[ConversationTurn] | None = None,
    context_mode: str = "full",
    answer_cache: str | None = None,
) -> dict:
    """answer_cache overrides ANSWER_CACHE for this call ("off", "read_write", "read_only")."""
    if answer_cache is not None and answer_cache not in config.VALID_ANSWER_CACHE:
        raise ValueError(f"answer_cache must be one of {', '.join(config.VALID_ANSWER_CACHE)}")
    # Retrieval only: BNS references (in the question or the anchoring previous question) become IPC.
    # Gemini still receives the user's own question, plus one note line on the BNS -> IPC mapping.
    retrieval_query, translations = translate_query(_build_retrieval_query(question, conversation_history))
    chunks = retrieve_cases(retrieval_query, n_cases=n_results)

    if not chunks:
        return {
            "answer": "No relevant judgments were found in the corpus for this question.",
            "verified": False,
            "sources_used": [],
            "unverified_citations": [],
            "cited_via_sources": [],
            "echoed_from_question": [],
            "translations": translations,
            "source_details": [],
            "answer_kind": "declined",
            "citation_mentions": [],
            "claim_support": _claim_support("", []),
        }

    prompt = build_prompt(
        question,
        chunks,
        persona=persona,
        conversation_history=conversation_history,
        context_mode=context_mode,
        translation_note=prompt_note(translations),
    )

    with gemini.use_answer_cache(answer_cache):
        response = _call_gemini_with_retry(prompt)
    answer_text = response.text
    from_cache = getattr(response, "answer_source", None) == "cache"

    known_case_names = [c["case_name"] for c in chunks]
    source_texts = [c.get("chunk_text") or c.get("snippet", "") for c in chunks]
    cited_cases = extract_cited_cases(answer_text, known_case_names)
    # Only the current question counts for echoes, not the conversation history.
    citations = classify_citations(answer_text, known_case_names, source_texts, question=question)

    result = {
        "answer": answer_text,
        "verified": len(citations["unverified_citations"]) == 0,
        "sources_used": cited_cases,
        "unverified_citations": citations["unverified_citations"],
        "cited_via_sources": citations["cited_via_sources"],
        "echoed_from_question": citations["echoed_from_question"],
        "retrieved_sources": known_case_names,
        "translations": translations,
        "source_details": source_details(chunks),
        "answer_source": "cache" if from_cache else "gemini",
        # D1: a decline ("not enough information", "no information about ...") is a state the
        # page shows, detected with the same patterns the QA evals use.
        "answer_kind": "declined" if is_insufficient_context(answer_text) else "answer",
        "citation_mentions": citation_mentions(answer_text, known_case_names, source_texts,
                                               question=question),
        # Additive: per-claim support from the answer text and these same chunks (no Gemini call).
        "claim_support": _claim_support(answer_text, chunks),
    }
    if from_cache:
        result["cached_at"] = response.cached_at
    return result


PASSAGE_MAX_CHARS = 400


def _claim_support(answer_text: str, chunks: list[dict]) -> dict | None:
    """claim_support.score_claims() for the response, or None if it fails (it must never break /ask).
    Imported here because claim_support uses this module's citation helpers."""
    import claim_support
    try:
        if not chunks:
            return claim_support.empty()
        return claim_support.score_claims(answer_text, chunks, years=years_by_case())
    except Exception as error:  # noqa: BLE001
        print(f"claim_support failed: {type(error).__name__}: {error}")
        return None


def source_details(chunks: list[dict]) -> list[dict]:
    """Per retrieved case (cited cases are among them), once, in retrieval order: its IPC
    sections and their BNS equivalents, so the Q&A page can show the same badges as /search,
    plus court, year and the passage Search shows for that chunk (its snippet, at most 200
    characters) for the citation preview."""
    details, seen = [], set()
    years = years_by_case()  # decision years for display; the prompt above keeps chunk["year"]
    for chunk in chunks:
        name = chunk.get("case_name")
        if not name or name in seen:
            continue
        seen.add(name)
        sections = list(chunk.get("ipc_sections") or [])
        details.append({"case_name": name, "ipc_sections": sections,
                        "bns_equivalents": bns_equivalents(sections),
                        "court": chunk.get("court") or "", "year": years.get(name, chunk.get("year")),
                        "passage": (chunk.get("snippet") or "")[:PASSAGE_MAX_CHARS],
                        # additive (feat/judgment-reader): open the judgment reader at this chunk,
                        # and whether the chunk is text from the next case in the law report
                        "chunk_id": chunk.get("chunk_id"),
                        "from_other_report": from_other_report(chunk.get("chunk_id"), chunk.get("chunk_text"))})
    return details


def persona_for_role(role: str) -> str:
    """The persona /ask uses for a signed-in role (fix/security, audit S2): the same string the
    frontend sent before (QuestionPage: the role itself; Student Chat: "student"), so prompts and
    saved answers are unchanged. Lawyer and judge have no PERSONA_INSTRUCTIONS entry, as before."""
    return role


@router.post("/ask")
def ask(request: AskRequest, user: CurrentUser = Depends(get_current_user), _limits: str = Depends(gemini_limits)):
    """Requires a login (S1). The persona comes from the token's role; request.persona is ignored."""
    if not request.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty")
    return ask_question(
        request.question,
        request.n_results,
        persona=persona_for_role(user.role),
        conversation_history=request.conversation_history,
    )


# --- Utility: run this directly if MODEL_NAME above ever errors out ---
# python -c "from qa import list_models; list_models()"
def list_models():
    for m in client.models.list():
        print(m.name)
