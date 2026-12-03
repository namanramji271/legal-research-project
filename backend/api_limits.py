"""FastAPI dependency for the rate limits on /ask and the Gemini-backed endpoints (ratelimit.py).

Separate from ratelimit.py so that gemini.py (imported by eval scripts) does not import auth.
"""

from __future__ import annotations

from fastapi import Depends, Request

import ratelimit
from auth import CurrentUser, get_current_user


async def gemini_limits(request: Request, user: CurrentUser = Depends(get_current_user)) -> str:
    """Async on purpose: it runs in the request's own context, so the user it marks for the daily
    cap (a ContextVar) reaches the endpoint, which FastAPI runs in a thread with a copy of it."""
    return ratelimit.start_gemini_request(request, user.user_id)
