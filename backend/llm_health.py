"""GET /health/llm: which provider and model answer, and (OpenRouter) the key's limits and usage.

Signed-in users only (there is no admin role; auth.VALID_ROLES). The API key and the key's label
(which shows part of the key) are never returned. No model call; one GET to OpenRouter /api/v1/key.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

import llm
from auth import CurrentUser, get_current_user

router = APIRouter()


@router.get("/health/llm")
def llm_health(_user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:
    return llm.health()
