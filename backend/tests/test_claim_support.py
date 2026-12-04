"""claim_support: splitter, scoring, labels, the attribution rule. Pure functions; no Gemini, no corpus."""
import json
from pathlib import Path

import pytest

import claim_support as cs

MITHU = "MITHU, ETC., ETC. versus STATE OF PUNJAB ETC. ETC. [1983] 2 S.C.R. 690"
ABID = "ABID versus STATE OF U. P. [1990] 1 S.C.R. 12"


def texts(answer):
    return [c["text"] for c in cs.split_claims(answer)]


# --- splitter --------------------------------------------------------------------------------

@pytest.mark.parametrize("sentence", [
    "The accused was convicted under s. 302 of the Penal Code for the murder of his brother.",
    "In Abid v. State of U. P. the Court considered the right of private defence carefully.",
    "The complaint was lodged by Smt. Kamla Devi before the police on the same night.",
    "Clause (1) of the section and clause (2) of the section are read together by courts.",
    "The judgment is reported as [1990] 1 S.C.R. 12 and was followed in later decisions.",
    "Justice K. M. Nanavati wrote the opinion for the bench in that appeal decisively.",
    "Sections 302 r/w 34, i.e. murder with common intention, were charged against all.",
    "The appellant (see Ex. P. 12, the dying declaration) named the accused clearly.",
])
def test_no_split_inside_legal_abbreviations(sentence):
    assert texts(sentence) == [sentence]


def test_splits_real_sentences_and_keeps_offsets():
    answer = "The accused acted in private defence. The court acquitted him of murder under s. 302! Why?"
    claims = cs.split_claims(answer)
    assert [answer[c["start"]:c["end"]] for c in claims] == [c["text"] for c in claims]
    assert claims[0]["text"] == "The accused acted in private defence."
    # "Why?" is too short to stand alone: merged into the sentence before it.
    assert claims[1]["text"].endswith("under s. 302! Why?")


def test_citation_stays_attached():
    answer = (f"Death is the exception and life imprisonment the rule for murder (Case: `{MITHU}`). "
              f"The accused had a right of private defence of the body. (Case: `{ABID}`).")
    got = texts(answer)
    assert len(got) == 2
    assert got[0].endswith(f"(Case: `{MITHU}`).")
    assert got[1].endswith(f"(Case: `{ABID}`).")


def test_headings_labels_lists_and_rules():
    answer = ("### Punishment for Murder\n"
              "**Requirement of Special Reasons:**\n"
              "* Under Section 302 IPC the punishment is death or imprisonment for life.\n"
              "1. Courts state special reasons when they impose death.\n"
              "---\n"
              "| a | b |\n| --- | --- |\n")
    got = texts(answer)
    assert got[0] == "Under Section 302 IPC the punishment is death or imprisonment for life."
    assert got[1] == "Courts state special reasons when they impose death."
    assert all("Punishment for Murder" not in t and "Special Reasons" not in t for t in got)


def test_leading_bold_label_kept_in_text_but_not_scored():
    claim = "**Normal Sentence vs. Exceptional Sentence:** Life imprisonment is the normal sentence."
    assert texts(claim) == [claim]
    assert set(cs.content_tokens(cs._strip_citations(claim))) == set(cs.content_tokens(
        "Life imprisonment is the normal sentence."))


# --- scoring ---------------------------------------------------------------------------------

def chunk(name, text, year=1983):
    return {"case_name": name, "chunk_text": text, "year": year, "court": "Supreme Court of India",
            "ipc_sections": ["302"]}


PASSAGE = ("The only option open to a court which convicts a person of murder is to impose either the "
           "sentence of life imprisonment or the sentence of death. The normal sentence for murder is life "
           "imprisonment. Section 354(3) requires special reasons for a sentence of death.")


def test_cited_supported_claim():
    answer = f"The normal sentence for murder is life imprisonment (Case: `{MITHU}`)."
    out = cs.score_claims(answer, [chunk(MITHU, PASSAGE)], years={MITHU: 1983})
    claim = out["claims"][0]
    assert claim["label"] == "supported" and claim["reason"] == "cited_passage"
    assert claim["cited_cases"] == [MITHU]
    assert claim["evidence"][0]["year"] == 1983 and "normal sentence" in claim["evidence"][0]["excerpt"]
    assert out["summary"] == {"supported": 1, "weak": 0, "unsupported": 0, "no_source": 0, "checked": 1}


def test_cited_claim_with_nothing_in_the_passage_is_unsupported():
    answer = f"Grave and sudden provocation reduces the offence to culpable homicide (Case: `{MITHU}`)."
    claim = cs.score_claims(answer, [chunk(MITHU, PASSAGE)])["claims"][0]
    assert claim["label"] == "unsupported" and claim["reason"] == "no_overlap"


def test_weakest_cited_link_decides():
    other = "The right of private defence of the body extends to causing death in some cases."
    answer = f"The normal sentence for murder is life imprisonment (Case: `{MITHU}`; Case: `{ABID}`)."
    claim = cs.score_claims(answer, [chunk(MITHU, PASSAGE), chunk(ABID, other)])["claims"][0]
    assert {e["case_name"]: e["label"] for e in claim["evidence"]} == {MITHU: "supported", ABID: "unsupported"}
    assert claim["label"] == "unsupported"


def test_uncited_claims():
    answer = ("The normal sentence for murder is life imprisonment.\n"
              "Bail for commercial quantity under the narcotics statute requires twin satisfaction recorded.\n"
              "This is not legal advice; consult a lawyer about your own situation.\n")
    labels = [(c["label"], c["reason"]) for c in cs.score_claims(answer, [chunk(MITHU, PASSAGE)])["claims"]]
    assert labels == [("supported", "uncited_passage"), ("unsupported", "no_overlap"), ("no-source", "general")]


def test_citation_not_among_sources_is_capped_at_weak():
    answer = "The normal sentence for murder is life imprisonment (Bachan Singh v. State of Punjab, AIR 1980 SC 898)."
    claim = cs.score_claims(answer, [chunk(MITHU, PASSAGE)])["claims"][0]
    assert claim["label"] == "weak" and claim["reason"] == "cited_case_not_in_sources"


def test_declined_answer_is_no_source():
    answer = "The provided context does not contain enough information to answer this question."
    out = cs.score_claims(answer, [chunk(MITHU, PASSAGE)])
    assert [c["label"] for c in out["claims"]] == ["no-source"]
    assert out["summary"]["checked"] == 0


REPORTED = ("While upholding the validity of the death sentence as a punishment for murder, a Constitution "
            "Bench of this Court ruled in Bachan Singh(') that death sentence can be imposed in a very "
            "exceptional class of cases - \"the rarest of rare cases\". The Indian Penal Code was passed in 1860.")


def test_reported_from_other_case():
    answer = (f"Courts can impose a sentence of death only in a very exceptional class of cases, the "
              f"rarest of rare cases (Case: `{MITHU}`).")
    claim = cs.score_claims(answer, [chunk(MITHU, REPORTED)])["claims"][0]
    assert claim["label"] == "weak" and claim["reason"] == "reported_from_other_case"
    assert claim["evidence"][0]["attributed_to"] == "Bachan Singh"


def test_attribution_ignores_the_cited_case_itself_and_uncited_claims():
    own = REPORTED.replace("Bachan Singh(')", "Mithu")
    answer = (f"Courts can impose a sentence of death only in a very exceptional class of cases, the "
              f"rarest of rare cases (Case: `{MITHU}`).")
    assert cs.score_claims(answer, [chunk(MITHU, own)])["claims"][0]["label"] == "supported"
    uncited = "Courts can impose a sentence of death only in a very exceptional class of cases, the rarest of rare cases."
    claim = cs.score_claims(uncited, [chunk(MITHU, REPORTED)])["claims"][0]
    assert claim["label"] == "supported" and claim["evidence"][0]["attributed_to"] is None


def test_deterministic_and_empty():
    answer = f"The normal sentence for murder is life imprisonment (Case: `{MITHU}`)."
    assert cs.score_claims(answer, [chunk(MITHU, PASSAGE)]) == cs.score_claims(answer, [chunk(MITHU, PASSAGE)])
    assert cs.empty()["claims"] == [] and cs.score_claims("", [])["claims"] == []


def test_thresholds_match_committed_calibration():
    path = Path(__file__).resolve().parents[1] / "eval" / "results" / "claim_support_calibration.json"
    if not path.is_file():
        pytest.skip("calibration not committed yet")
    frozen = json.loads(path.read_text(encoding="utf-8"))["thresholds"]
    assert (cs.SUPPORTED_MIN, cs.WEAK_MIN) == (frozen["supported"], frozen["weak"])
