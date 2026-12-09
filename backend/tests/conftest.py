"""Shared test setup: LLM_PROVIDER=gemini with a dummy key (no OpenRouter key needed), and
rate-limit counts (ratelimit.py, in memory) start empty for every test, so logins and requests in
one test never trip a limit in another."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

# Tests run on the Gemini provider with a dummy key, so CI needs no OpenRouter key and no test
# reaches a real model (llm.py). LLM_PROVIDER is forced here, before any app module is imported,
# and again per test below (eval modules also set it at import).
os.environ["LLM_PROVIDER"] = "gemini"
os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import ratelimit  # noqa: E402


@pytest.fixture(autouse=True)
def _gemini_provider(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")


@pytest.fixture(autouse=True)
def _fresh_rate_limits():
    ratelimit.reset()
    yield
    ratelimit.reset()
