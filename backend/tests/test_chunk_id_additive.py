"""The additive chunk_id (feat/judgment-reader): retriever records, /ask source_details and
claim-support links carry it; prompts, answer-cache keys, claim labels and the document features'
records do not change. No index, network or Gemini."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from rank_bm25 import BM25Okapi

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")
os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-for-chunk-id")

import bm25_search  # noqa: E402
import claim_support  # noqa: E402
import documents  # noqa: E402
import gemini  # noqa: E402
import qa  # noqa: E402

ABID = "ABID versus STATE OF U. P. [1990] 1 S.C.R. 12"
KEHAR = "KEHAR SINGH AND ORS versus STATE (DELHI ADMN.) [1988] SUPP. 2 S.C.R. 24"
TEXT_ABID = ("The right of private defence of the body extends to causing death when the assault "
             "reasonably causes the apprehension that death or grievous hurt will otherwise follow.")
TEXT_KEHAR = "Common intention requires a prior meeting of minds and participation in the criminal act."


def _chunks(with_id: bool) -> list[dict]:
    chunks = [
        {"case_name": ABID, "court": "Supreme Court of India", "year": 1990, "ipc_sections": ["302", "97"],
         "snippet": TEXT_ABID[:200], "chunk_text": TEXT_ABID, "score": 12.0},
        {"case_name": KEHAR, "court": "Supreme Court of India", "year": 1988, "ipc_sections": ["34"],
         "snippet": TEXT_KEHAR, "chunk_text": TEXT_KEHAR, "score": 8.0},
    ]
    if with_id:
        chunks[0]["chunk_id"], chunks[1]["chunk_id"] = "1990_1_12_20_c004", "S_1988_2_24_99_c011"
    return chunks


HISTORY = [qa.ConversationTurn(question="What is private defence?", answer="It is a right.")]


@pytest.mark.parametrize("persona", [None, "lawyer", "judge", "student", "public"])
@pytest.mark.parametrize("context_mode", ["full", "snippet"])
def test_build_prompt_and_cache_key_are_byte_identical_with_chunk_id(persona, context_mode):
    def prompt(with_id: bool) -> str:
        return qa.build_prompt("When does private defence extend to causing death?", _chunks(with_id),
                               persona=persona, conversation_history=HISTORY, context_mode=context_mode,
                               translation_note="Note: the judgments use IPC numbers.")

    without, with_ = prompt(False), prompt(True)
    assert with_.encode("utf-8") == without.encode("utf-8")
    assert "c004" not in with_ and "chunk_id" not in with_
    assert gemini.cache_key(with_, qa.MODEL_NAME) == gemini.cache_key(without, qa.MODEL_NAME)


def test_bm25_chunk_records_carry_the_chunk_id_from_the_index(monkeypatch):
    # a third, unrelated chunk so that BM25's idf is positive for the query words
    docs = [TEXT_ABID, TEXT_KEHAR, "The appeal concerns a tax on vegetables sold in the market."]
    metadatas = [{"case_name": ABID, "court": "SC", "year": 1990, "ipc_sections": '["302"]',
                  "chunk_id": "1990_1_12_20_c004"},
                 {"case_name": KEHAR, "court": "SC", "year": 1988, "ipc_sections": '["34"]'},  # v1: no id
                 {"case_name": "OTHER", "court": "SC", "year": 1952, "ipc_sections": "[]", "chunk_id": "x_c000"}]
    index = bm25_search.BM25JudgmentIndex(
        index=BM25Okapi([bm25_search._tokenize(d) for d in docs]), documents=docs, metadatas=metadatas)
    monkeypatch.setattr(bm25_search, "get_bm25_index", lambda *a, **k: index)
    results = {r["case_name"]: r for r in bm25_search.bm25_search_chunks("private defence death common intention")}
    assert results[ABID]["chunk_id"] == "1990_1_12_20_c004"
    assert results[KEHAR]["chunk_id"] is None


def test_source_details_carry_the_chunk_id_and_none_without_one():
    with_ids = qa.source_details(_chunks(True))
    assert [d["chunk_id"] for d in with_ids] == ["1990_1_12_20_c004", "S_1988_2_24_99_c011"]
    assert [d["chunk_id"] for d in qa.source_details(_chunks(False))] == [None, None]


ANSWER = (f"In {ABID}, the Court held that the right of private defence of the body extends to causing "
          "death when the assault reasonably causes the apprehension of death or grievous hurt. "
          "Common intention requires a prior meeting of minds.")


def _strip_ids(result: dict) -> dict:
    for claim in result["claims"]:
        for link in claim["evidence"]:
            link.pop("chunk_id")
    return result


def test_claim_support_links_carry_the_chunk_id_and_labels_do_not_change():
    with_ids = claim_support.score_claims(ANSWER, _chunks(True))
    without = claim_support.score_claims(ANSWER, _chunks(False))
    links = [link for claim in with_ids["claims"] for link in claim["evidence"]]
    assert links and all("chunk_id" in link for link in links)
    by_case = {link["case_name"]: link["chunk_id"] for link in links}
    assert by_case[ABID] == "1990_1_12_20_c004"
    assert _strip_ids(with_ids) == _strip_ids(without)


def test_document_features_keep_their_old_record_keys():
    records = documents._public_records(_chunks(True))
    assert all("chunk_id" not in r and "score" not in r for r in records)
