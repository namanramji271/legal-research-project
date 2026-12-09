"""/ask claim_support (feat/claim-support): additive, computed after the answer for fresh and cached
answers alike, no extra Gemini call, prompt and other fields unchanged. Gemini is faked at the network
layer (llm._gemini_client().models.generate_content); the answer cache lives in tmp_path."""
from __future__ import annotations

import dataclasses
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")

import answer_cache  # noqa: E402
import claim_support  # noqa: E402
import config  # noqa: E402
import llm  # noqa: E402
import qa  # noqa: E402

MITHU = "MITHU, ETC., ETC. versus STATE OF PUNJAB ETC. ETC. [1983] 2 S.C.R. 690"
PASSAGE = ("The only option open to a court which convicts a person of murder is to impose either the sentence "
           "of life imprisonment or the sentence of death. The normal sentence for murder is life imprisonment.")
CHUNKS = [{"case_name": MITHU, "court": "Supreme Court of India", "year": 1983, "ipc_sections": ["302", "303"],
           "snippet": PASSAGE[:200], "chunk_text": PASSAGE, "score": 20.0}]
ANSWER = (f"The normal sentence for murder is life imprisonment (Case: `{MITHU}`).\n"
          "Bail under the narcotics statute needs twin conditions recorded by the court.\n")
OLD_FIELDS = {"answer", "verified", "sources_used", "unverified_citations", "cited_via_sources",
              "echoed_from_question", "retrieved_sources", "translations", "source_details", "answer_source",
              "answer_kind", "citation_mentions"}


@pytest.fixture
def network(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    calls: list[str] = []

    class Client:
        class models:  # noqa: N801
            @staticmethod
            def generate_content(*, model, contents, config=None):
                calls.append(contents)
                return SimpleNamespace(text=ANSWER)

    monkeypatch.setattr(llm, "_gemini_client", lambda: Client)
    monkeypatch.setattr(qa, "retrieve_cases", lambda query, n_cases: [dict(c) for c in CHUNKS])
    monkeypatch.setattr(answer_cache, "APP_CACHE_DIR", tmp_path / "answers")
    monkeypatch.setattr(config, "SETTINGS", dataclasses.replace(config.SETTINGS, answer_cache="read_write"))
    return calls


def test_fresh_and_cached_answers_both_get_claim_support(network) -> None:
    fresh = qa.ask_question("What is the normal sentence for murder?")
    cached = qa.ask_question("What is the normal sentence for murder?")
    assert len(network) == 1, "one Gemini request; claim support adds none and the second is a cache hit"
    assert fresh["answer_source"] == "gemini" and cached["answer_source"] == "cache"
    for result in (fresh, cached):
        support = result["claim_support"]
        assert [c["label"] for c in support["claims"]] == ["supported", "unsupported"]
        assert support["claims"][0]["cited_cases"] == [MITHU]
        assert support["summary"] == {"supported": 1, "weak": 0, "unsupported": 1, "no_source": 0, "checked": 2}
        assert support["thresholds"] == {"supported": claim_support.SUPPORTED_MIN, "weak": claim_support.WEAK_MIN}
    assert fresh["claim_support"] == cached["claim_support"]


def test_additive_only(network) -> None:
    result = qa.ask_question("What is the normal sentence for murder?")
    # answered_by (feat/openrouter): "provider:model" of a live answer.
    assert set(result) == OLD_FIELDS | {"claim_support", "answered_by"}
    assert result["answered_by"] == "gemini:gemini-3.6-flash"
    assert network[0] == qa.build_prompt("What is the normal sentence for murder?", CHUNKS, persona=None,
                                         conversation_history=None)


def test_nothing_retrieved_gives_empty_claim_support(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(qa, "retrieve_cases", lambda query, n_cases: [])
    assert qa.ask_question("dgadfad sdfsdf")["claim_support"]["claims"] == []


def test_a_claim_support_failure_never_breaks_ask(network, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_args, **_kwargs):
        raise ValueError("boom")

    monkeypatch.setattr(claim_support, "score_claims", boom)
    result = qa.ask_question("What is the normal sentence for murder?")
    assert result["claim_support"] is None and result["answer"] == ANSWER
