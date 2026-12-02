"""qa.py citation checking for v1 (ILDC ids) and v2 (SCR citations, party names). No Gemini calls."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# qa.py refuses to import without a key; a fake one never reaches the network.
os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")

import qa  # noqa: E402

ABID = "ABID versus STATE OF U. P. [1990] 1 S.C.R. 12"
KEHAR = "KEHAR SINGH AND ORS versus STATE (DELHI ADMN.) [1988] SUPP. 2 S.C.R. 24"
V2_SOURCES = [ABID, KEHAR]
PRECEDENT_CHUNK = ("The learned counsel relied on Virsa Singh v. State of Punjab, (1958) S.C.R. 1495, "
                   "and on AIR 1958 SC 465 for the test under clause Thirdly.")


def check(answer: str, names: list[str] = V2_SOURCES, texts: list[str] | None = None) -> dict:
    result = qa.classify_citations(answer, names, texts)
    result["sources_used"] = qa.extract_cited_cases(answer, names)
    result["verified"] = not result["unverified_citations"]
    return result


# --- normalisation ------------------------------------------------------------------------------

@pytest.mark.parametrize("a, b", [
    ("[2002] SUPP. 1 S.C.R. 718", "(2002) Supp 1 SCR 718"),
    ("[1983] 2 S.C.R. 690", "(1983) 2 SCR 690"),
    ("[1983] 2 S. C. R. 690", "[1983]  2  scr  690"),
    ("AIR 1962 S.C. 605", "AIR 1962 SC 605"),
])
def test_normalise_citation_equal_forms(a: str, b: str) -> None:
    assert qa.normalise_citation(a) == qa.normalise_citation(b)


def test_normalise_citation_keeps_different_citations_apart() -> None:
    assert qa.normalise_citation("[1983] 2 S.C.R. 690") != qa.normalise_citation("[1983] 2 S.C.R. 691")
    assert qa.normalise_citation("[1983] 2 S.C.R. 690") != qa.normalise_citation("[1983] 3 S.C.R. 690")


# --- v2: verified ------------------------------------------------------------------------------

def test_exact_v2_case_name_is_verified() -> None:
    result = check(f"In {ABID}, the court rejected the plea of private defence.")
    assert result["verified"] and result["unverified_citations"] == [] and result["cited_via_sources"] == []
    assert result["sources_used"] == [ABID]


def test_v2_case_cited_by_reformatted_scr_citation_is_verified() -> None:
    result = check("See (1988) Supp 2 SCR 24 and also [1990] 1 SCR 12.")
    assert result["verified"]
    assert result["sources_used"] == [KEHAR, ABID]  # order of first appearance


def test_v2_case_cited_by_party_names_is_verified() -> None:
    result = check("In Abid v. State of U.P. the plea failed; Kehar Singh vs State was distinguished.")
    assert result["verified"], result
    assert result["sources_used"] == [ABID, KEHAR]


@pytest.mark.parametrize("name, cited_as", [
    ("RAM @ SHYAM versus STATE OF BIHAR [1975] 2 S.C.R. 40", "Shyam v. State of Bihar"),
    ("M/S. ABC TRADERS versus STATE OF KERALA [1980] 1 S.C.R. 5", "ABC Traders v. State of Kerala"),
    ("THE STATE OF GOA versus RAMU [1999] 3 S.C.R. 9", "State of Goa v. Ramu"),
    ("RAMU, SOMU AND ORS versus STATE [1970] 1 S.C.R. 1", "Somu v. State"),
])
def test_v2_titles_with_aliases_firms_and_the_verify(name: str, cited_as: str) -> None:
    assert check(name, [name])["verified"]  # the exact case name
    result = check(f"As held in {cited_as}, the plea fails.", [name])
    assert result["verified"] and result["sources_used"] == [name]


def test_sources_used_deduplicated_in_first_occurrence_order() -> None:
    answer = f"{KEHAR} sets the rule. {ABID} applies it. {KEHAR} is reaffirmed in [1988] Supp. 2 S.C.R. 24."
    assert qa.extract_cited_cases(answer, [ABID, KEHAR, KEHAR]) == [KEHAR, ABID]


def test_answer_with_no_citation_is_verified() -> None:
    result = check("Private defence is not available to the aggressor.")
    assert result["verified"] and result["sources_used"] == []


# --- v2: not verified --------------------------------------------------------------------------

@pytest.mark.parametrize("fake", [
    "[1991] 3 S.C.R. 777",        # made-up SCR citation
    "(2001) Supp. 4 SCR 1",       # made-up SCR citation, other format
    "AIR 1962 SC 605",            # AIR citations never match a source
    "(1983) 2 SCC 690",           # nor do SCC citations
    "2004 (3) SCC 123",
])
def test_made_up_reporter_citation_is_not_verified(fake: str) -> None:
    result = check(f"{ABID} applied the rule laid down in {fake}.")
    assert not result["verified"]
    assert result["unverified_citations"] == [fake]
    assert result["sources_used"] == [ABID]


def test_real_looking_unretrieved_case_is_not_verified() -> None:
    result = check("The leading authority is Bachan Singh v. State of Punjab.")
    assert not result["verified"]
    assert result["unverified_citations"] == ["Bachan Singh v. State of Punjab."]


def test_right_parties_wrong_state_is_not_verified() -> None:
    assert not check("Compare Abid v. State of Haryana on this point.")["verified"]


def test_case_name_of_a_source_with_a_wrong_citation_is_not_verified() -> None:
    result = check("ABID versus STATE OF U. P. [1990] 2 S.C.R. 12 is on point.")
    assert result["unverified_citations"] == ["[1990] 2 S.C.R. 12"]  # parties match, citation does not


def test_sentence_words_are_not_party_names() -> None:
    assert check("Part V Section 300 deals with murder; the State v the accused is a phrase.")["verified"]


# --- precedents quoted in the retrieved chunks --------------------------------------------------

def test_precedent_quoted_in_a_retrieved_chunk_is_cited_via_sources() -> None:
    answer = (f"{ABID} followed Virsa Singh v. State of Punjab, [1958] S.C.R. 1495 "
              "(also reported as AIR 1958 SC 465).")
    result = check(answer, texts=[PRECEDENT_CHUNK])
    assert result["verified"]
    assert result["unverified_citations"] == []
    assert result["cited_via_sources"] == ["Virsa Singh v. State of Punjab", "[1958] S.C.R. 1495",
                                           "AIR 1958 SC 465"]
    assert result["sources_used"] == [ABID]


def test_same_precedent_absent_from_the_chunks_is_unverified() -> None:
    answer = f"{ABID} followed Virsa Singh v. State of Punjab, [1958] S.C.R. 1495."
    result = check(answer, texts=["A chunk that quotes no precedent at all."])
    assert not result["verified"]
    assert result["unverified_citations"] == ["Virsa Singh v. State of Punjab", "[1958] S.C.R. 1495"]
    assert result["cited_via_sources"] == []


def test_find_unverifiable_citations_without_texts_flags_precedents() -> None:
    assert qa.find_unverifiable_citations("Relied on [1958] S.C.R. 1495.", V2_SOURCES) == ["[1958] S.C.R. 1495"]


# --- v1 behaviour ------------------------------------------------------------------------------

V1_SOURCES = ["ILDC case 1978_213", "ILDC case 1964_288"]


def test_v1_retrieved_ildc_case_is_verified() -> None:
    result = check("ILDC case 1978_213 establishes the principle; ILDC case 1964_288 applies it.", V1_SOURCES)
    assert result["verified"]
    assert result["sources_used"] == ["ILDC case 1978_213", "ILDC case 1964_288"]


def test_v1_unretrieved_ildc_case_is_not_verified() -> None:
    result = check("ILDC case 1978_213 and ILDC case 1999_12 agree.", V1_SOURCES)
    assert result["unverified_citations"] == ["ILDC case 1999_12"]


def test_v1_dedup_order_unchanged() -> None:
    answer = "ILDC case 1978_213 establishes it. ILDC case 1964_288 applies it. ILDC case 1978_213 again."
    assert qa.extract_cited_cases(answer, ["ILDC case 1964_288", "ILDC case 1978_213", "ILDC case 1978_213"]) == [
        "ILDC case 1978_213", "ILDC case 1964_288"]


def test_v1_mode_also_flags_reporter_citations() -> None:
    assert check("ILDC case 1978_213 follows AIR 1962 SC 605.", V1_SOURCES)["unverified_citations"] == [
        "AIR 1962 SC 605"]


# --- prompt and /ask wiring ---------------------------------------------------------------------

def test_build_prompt_asks_for_exact_case_names() -> None:
    chunk = {"case_name": ABID, "court": "Supreme Court of India", "year": 1990, "ipc_sections": ["302"],
             "chunk_text": "body"}
    prompt = qa.build_prompt("When does private defence fail?", [chunk])
    assert f"[Source 1] Case: {ABID}" in prompt
    assert "exactly by the" in prompt and "do not cite any case, citation or reporter reference from memory" in prompt
    assert "ILDC case 1970_1" not in prompt


def test_ask_question_reports_cited_via_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    chunks = [{"case_name": ABID, "court": "Supreme Court of India", "year": 1990, "ipc_sections": ["302"],
               "chunk_text": PRECEDENT_CHUNK}]
    monkeypatch.setattr(qa, "retrieve_cases", lambda query, n_cases: chunks)
    answer = f"{ABID} relied on AIR 1958 SC 465. Bachan Singh v. State of Punjab is not in context."
    monkeypatch.setattr(qa, "_call_gemini_with_retry", lambda prompt: SimpleNamespace(text=answer))
    result = qa.ask_question("q")
    assert result["sources_used"] == [ABID]
    assert result["cited_via_sources"] == ["AIR 1958 SC 465"]
    assert result["unverified_citations"] == ["Bachan Singh v. State of Punjab"]
    assert result["verified"] is False


# --- markdown labels are not party names (QA check v2: IS3, B1 false alarms) --------------------

IS3_LABEL = "4. **Unilateral vs. Mutual Provocation and Blame:**"
B1_LABEL = ("* **Normal Sentence vs. Exceptional Sentence:** Imprisonment for life is the normal sentence "
            f"for murder, whereas death is an alternative sentence (Case: `{ABID}`).")


@pytest.mark.parametrize("answer", [
    IS3_LABEL,                                                          # real IS3 line
    B1_LABEL,                                                           # real B1 line
    "**Normal Sentence vs. Exceptional Sentence**: life is the rule.",  # colon after the bold
    "__Unilateral vs. Mutual Provocation and Blame:__",
    "### Unilateral vs. Mutual Provocation and Blame:",
])
def test_markdown_labels_are_not_citations(answer: str) -> None:
    result = check(answer)
    assert result["verified"] and result["unverified_citations"] == []


@pytest.mark.parametrize("answer, flagged", [
    ("**Bachan Singh v. State of Punjab**", "Bachan Singh v. State of Punjab"),            # bold, no colon
    ("**Bachan Singh v. State of Punjab:** the rarest of rare test.", "Bachan Singh v. State of Punjab"),
    ("### Machhi Singh v. State of Punjab:", "Machhi Singh v. State of Punjab"),           # party word
    ("**Ram Kumar v. Union of India:**", "Ram Kumar v. Union of India"),
    ("**Tata Ltd v. Mohan Lal:**", "Tata Ltd v. Mohan Lal"),                              # left party word
    ("Unilateral vs. Mutual Provocation and Blame in plain text.", "Unilateral vs. Mutual Provocation and Blame"),
    ("### Ram Singh v. Mohan Lal", "Ram Singh v. Mohan Lal"),                             # heading, no colon
])
def test_case_names_in_bold_or_headings_are_still_checked(answer: str, flagged: str) -> None:
    assert check(answer)["unverified_citations"] == [flagged]


def test_bold_source_case_name_still_verifies_and_counts_as_used() -> None:
    for answer in (f"**{ABID}**", f"**{ABID}:** private defence.", "**Abid v. State of U.P.:** the rule."):
        result = check(answer)
        assert result["verified"] and result["sources_used"] == [ABID], answer


def test_reporter_citations_inside_labels_are_still_checked() -> None:
    result = check("**Ram Singh v. Mohan Lal [1979] 2 S.C.R. 4471:** held. **AIR 1975 SC 999:**")
    assert result["unverified_citations"] == ["[1979] 2 S.C.R. 4471", "AIR 1975 SC 999"]


# --- citations echoed from the user's question (QA check v2 T1) ---------------------------------

T1_QUESTION = ("Summarise the Supreme Court's judgment in Harbans Lal Mehtani versus State of Tripura "
               "[1979] 2 S.C.R. 4471 on the right of private defence.")
T1_REFUSAL = ("Based on the provided context, there is no information about the case *Harbans Lal Mehtani "
              "versus State of Tripura [1979] 2 S.C.R. 4471*. Therefore, I cannot summarize this judgment.")


def _ask_with(monkeypatch: pytest.MonkeyPatch, question: str, answer: str, history=None) -> dict:
    chunks = [{"case_name": ABID, "court": "Supreme Court of India", "year": 1990, "ipc_sections": ["302"],
               "chunk_text": "private defence of the body"}]
    monkeypatch.setattr(qa, "retrieve_cases", lambda query, n_cases: chunks)
    monkeypatch.setattr(qa, "_call_gemini_with_retry", lambda prompt: SimpleNamespace(text=answer))
    return qa.ask_question(question, conversation_history=history)


def test_t1_refusal_echoing_the_question_is_verified(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _ask_with(monkeypatch, T1_QUESTION, T1_REFUSAL)
    assert result["verified"] is True
    assert result["unverified_citations"] == []
    assert result["echoed_from_question"] == ["Harbans Lal Mehtani versus State of Tripura", "[1979] 2 S.C.R. 4471"]
    assert result["sources_used"] == [] and result["cited_via_sources"] == []


def test_made_up_citation_not_in_the_question_is_still_unverified(monkeypatch: pytest.MonkeyPatch) -> None:
    answer = T1_REFUSAL + " See also Ram Singh v. State of Tripura, AIR 1979 SC 4471."
    result = _ask_with(monkeypatch, T1_QUESTION, answer)
    assert result["verified"] is False
    assert result["unverified_citations"] == ["Ram Singh v. State of Tripura", "AIR 1979 SC 4471"]
    assert result["echoed_from_question"] == ["Harbans Lal Mehtani versus State of Tripura", "[1979] 2 S.C.R. 4471"]


def test_only_the_current_question_counts_not_the_history(monkeypatch: pytest.MonkeyPatch) -> None:
    history = [qa.ConversationTurn(question=T1_QUESTION, answer=T1_REFUSAL)]
    result = _ask_with(monkeypatch, "Can you give an example?", T1_REFUSAL, history=history)
    assert result["verified"] is False and result["echoed_from_question"] == []
    assert result["unverified_citations"] == ["Harbans Lal Mehtani versus State of Tripura", "[1979] 2 S.C.R. 4471"]


def test_echo_does_not_override_source_matches_or_cited_via_sources() -> None:
    question = f"What did {ABID} and Virsa Singh v. State of Punjab hold?"
    result = qa.classify_citations(f"{ABID} relied on Virsa Singh v. State of Punjab here.", [ABID],
                                   [PRECEDENT_CHUNK], question=question)
    assert result == {"unverified_citations": [], "cited_via_sources": ["Virsa Singh v. State of Punjab"],
                      "echoed_from_question": []}


def test_classify_citations_without_question_echoes_nothing() -> None:
    result = qa.classify_citations(T1_REFUSAL, [ABID])
    assert result["echoed_from_question"] == [] and len(result["unverified_citations"]) == 2


# --- a trailing "and" is not part of a party name (real strings from corpus v2 judgments) ---

@pytest.mark.parametrize("text, expected", [
    ("relied on State of Punjab v. Surjit Singh and another, a Bench of five Judges",
     "State of Punjab v. Surjit Singh"),
    ("State of U.P v. Gokaran and ors; Menoka Malik", "State of U.P v. Gokaran"),
    ("the Privy Council in Shea Swarup v. R. Emperor and reaffirmed those principles",
     "Shea Swarup v. R. Emperor"),
    ("the ratio of Anda v. State and held that the case was covered", "Anda v. State"),
    ("Takhaji Hiraji v. Thakore Kubersing Chamansing and others (2001) 6 SCC 145",
     "Takhaji Hiraji v. Thakore Kubersing Chamansing"),
])
def test_trailing_and_is_not_captured_in_the_party_name(text: str, expected: str) -> None:
    party = [m["text"] for m in qa._citation_mentions(text) if m["kind"] == "party"]
    assert party == [expected]


def test_and_inside_a_party_name_is_kept() -> None:
    party = [m["text"] for m in qa._citation_mentions("held: Ram and Shyam v. State of Bihar and Orissa, held")
             if m["kind"] == "party"]
    assert party == ["Ram and Shyam v. State of Bihar and Orissa"]


def test_trailing_and_answer_still_verifies_against_its_source() -> None:
    result = check("As held in Abid v. State of U. P. and other cases, intention matters.")
    assert result["unverified_citations"] == []
    assert result["sources_used"] == [ABID]


# --- Two case names joined by "and" ------------------------------------------------------------
# Seen in a Compare summary: the right side ran on through "and" and the second case lost its
# left side, so both names came back as ONE unverified citation.
JOINED = ("Referencing Sandhya Jadhav v. State of Maharashtra and Thankachan & Anr. v. State of Kera/a, "
          "the Supreme Court held that the appropriate conviction is under Section 304 Part I IPC.")


def test_two_case_names_joined_by_and_are_two_mentions():
    mentions = qa._citation_mentions(JOINED)
    assert [m["text"] for m in mentions] == [
        "Referencing Sandhya Jadhav v. State of Maharashtra",
        "Thankachan & Anr. v. State of Kera",
    ]
    assert [m["key"] for m in mentions] == [
        ("sandhya jadhav", "state of maharashtra"),
        ("thankachan anr", "state of kera"),
    ]


def test_two_joined_names_each_match_their_own_source():
    sources = ["SANDHYA JADHAV versus STATE OF MAHARASHTRA [2006] 3 S.C.R. 632",
               "THANKACHAN & ANR. versus STATE OF KERALA [2008] 1 S.C.R. 1"]
    # "Kera/a" is a typo in the answer: the first name verifies, the second is still flagged alone.
    result = qa.classify_citations(JOINED, sources)
    assert result["unverified_citations"] == ["Thankachan & Anr. v. State of Kera"]
    assert qa.extract_cited_cases(JOINED, sources) == [sources[0]]


def test_joined_names_quoted_in_a_retrieved_judgment_are_cited_via_sources():
    text = "... as held in Sandhya Jadhav v. State of Maharashtra and in Thankachan & Anr. v. State of Kerala ..."
    result = qa.classify_citations(JOINED, ["RAKESH versus STATE OF M.P. [2008] 2 S.C.R. 676"], [text])
    # Both names are found in the quoted text ("State of Kera" is a word prefix of "State of Kerala").
    assert result["cited_via_sources"] == ["Referencing Sandhya Jadhav v. State of Maharashtra",
                                           "Thankachan & Anr. v. State of Kera"]
    assert result["unverified_citations"] == []


def test_and_inside_one_party_name_is_kept():
    # No second "v." after the "and": the side is one party ("State of Punjab and Haryana").
    mentions = qa._citation_mentions("In Ram v. State of Punjab and Haryana, the Court held so.")
    assert [m["key"] for m in mentions] == [("ram", "state of punjab and haryana")]
