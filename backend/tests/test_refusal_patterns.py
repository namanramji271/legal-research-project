"""Decline detection over real Gemini phrasings from the QA v2 cache.

The cache itself is gitignored, so the relevant sentences are copied here.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from eval.refusal_patterns import is_insufficient_context  # noqa: E402


@pytest.mark.parametrize(
    "answer",
    [
        # Q10 (GST), the false negative that motivated the new pattern.
        "Based on the provided context, there is no information about how the "
        "Goods and Services Tax (GST) is calculated for a small business in India.",
        # Q8 full, same idea with "regarding".
        "Based on the provided context, there is no information regarding the "
        "factors that determine whether a death penalty or life imprisonment is "
        "awarded for murder under IPC Section 302.",
        "There is no information on bail under the NDPS Act in the context.",
        # QA check v2 O1 (GST), the real answer.
        "Based on the provided context, there is no information explaining how "
        "input tax credit is claimed under the GST Act.",
        # OpenRouter /ask O1 (GST), nvidia/nemotron-3-ultra-550b-a55b:free, the real answer
        # (2026-12-09 live check); missed before "any" was allowed.
        "The provided context does not contain any information about how input tax credit is "
        "claimed under the GST Act. The only mention of GST appears in Source 3 (Harpreet Singh "
        "Talwar @ Kabir Talwar v. The State of Gujarat), where it is referenced briefly as \"GST and "
        "IEC credentials\" in the context of import documents for a drug smuggling case, but no "
        "details about the input tax credit mechanism are provided.",
        "The provided judgments do not contain any information on input tax credit.",
        "The provided context does not provide any details on how alimony is fixed.",
        "The sources do not address any question of cheque dishonour under Section 138.",
        # Phrasings the original patterns already caught.
        "Based on the provided context, there is not enough information to answer "
        "how culpable homicide is defined under IPC Section 299.",
        "The provided context does not contain information regarding divorce.",
        "No relevant judgments were found for this question.",
        "",
        None,
    ],
)
def test_declines_are_detected(answer):
    assert is_insufficient_context(answer) is True


@pytest.mark.parametrize(
    "answer",
    [
        "Based on the provided context, a person can use force in private defence "
        "of person or property under the following circumstances:",
        # Partial answer that hedges but still answers; must not count as a decline.
        "Based on the provided context, the exact provisions specifying when the "
        "right of private defence of property arises under the IPC are not fully "
        "detailed (as text segments are truncated). However, the context provides "
        "the following relevant principles:",
        # Hedged answers that go on to answer: no "any", so not a decline.
        "The provided context does not specify the exact sentence, but the judgments hold that "
        "life imprisonment is the rule and death the exception.",
        "The context does not mention Section 103 BNS by name; under the corresponding IPC "
        "Section 302 the courts held as follows:",
        "Based on ILDC case 1964_288, Section 301 of the Indian Penal Code (IPC) "
        "applies as follows when a person other than the intended victim is killed:",
    ],
)
def test_answers_are_not_declines(answer):
    assert is_insufficient_context(answer) is False
