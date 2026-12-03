"""Rate limits and the daily Gemini cap (fix/security, audit S1/S4).

Why a small in-memory limiter and not a library: the backend runs as one uvicorn process, the
limits are few and fixed, and slowapi (the usual choice) is not installed and adds a dependency
for what is about 100 lines here. The cost: counts live in memory, so they reset when the server
restarts, and several worker processes would each keep their own counts (that would need a shared
store such as Redis). Sliding windows, one lock.

Three kinds of limit, all configurable from the environment (RATE_LIMITS=off disables them):
- Per-minute limits on Gemini-backed endpoints, per user and per IP. They count every request,
  saved answers included, because each one still runs retrieval; they are high enough to click
  through several saved example questions in a row (the defaults allow 10 per user per minute).
- A daily cap on calls that actually reach Gemini, per user (and optionally in total). A saved
  answer served from the answer cache never counts: gemini.cached_generate() charges the cap only
  on a cache miss, just before calling Gemini. Evals and scripts run without a signed-in user and
  are never capped.
- Login: attempts per IP per minute, and failed attempts per username per 15 minutes.

A hit is a calm 429 with Retry-After; the frontend shows it like the busy state.
"""

from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque
from contextvars import ContextVar

from fastapi import HTTPException, Request

MINUTE = 60
DAY = 24 * 60 * 60
LOGIN_FAILURE_WINDOW = 15 * 60


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


class Limits:
    """Read once at import; tests replace attributes on LIMITS directly."""

    def __init__(self) -> None:
        self.enabled = os.environ.get("RATE_LIMITS", "on").strip().lower() != "off"
        self.gemini_user_per_minute = _int_env("RATE_GEMINI_USER_PER_MIN", 10)
        self.gemini_ip_per_minute = _int_env("RATE_GEMINI_IP_PER_MIN", 30)
        self.gemini_daily_per_user = _int_env("GEMINI_DAILY_CAP_PER_USER", 20)
        self.gemini_daily_total = _int_env("GEMINI_DAILY_CAP_TOTAL", 0)  # 0 = no total cap
        self.login_ip_per_minute = _int_env("RATE_LOGIN_IP_PER_MIN", 20)
        self.login_failures_per_user = _int_env("RATE_LOGIN_FAILURES_PER_USER", 10)


LIMITS = Limits()

TOO_MANY = "Too many requests right now. Please wait a minute and try again."
DAILY_CAP = ("You have reached today's limit for new answers. Saved answers still work; "
             "new ones are available again tomorrow.")
TOO_MANY_LOGINS = "Too many sign-in attempts. Please wait a few minutes and try again."


class RateLimited(HTTPException):
    def __init__(self, detail: str, retry_after: float) -> None:
        super().__init__(status_code=429, detail=detail,
                         headers={"Retry-After": str(max(1, int(retry_after + 0.999)))})


class _Windows:
    """Timestamps per key; hit() records an event unless the key is at its limit."""

    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, window: float, now: float) -> deque[float]:
        events = self._events[key]
        while events and events[0] <= now - window:
            events.popleft()
        return events

    def retry_after(self, key: str, limit: int, window: float) -> float | None:
        """Seconds until the key is under its limit, or None if it is under it now."""
        now = time.monotonic()
        with self._lock:
            events = self._prune(key, window, now)
            return events[0] + window - now if len(events) >= limit else None

    def hit(self, key: str, limit: int, window: float) -> float | None:
        now = time.monotonic()
        with self._lock:
            events = self._prune(key, window, now)
            if len(events) >= limit:
                return events[0] + window - now
            events.append(now)
            return None

    def count(self, key: str, window: float) -> int:
        with self._lock:
            return len(self._prune(key, window, time.monotonic()))

    def clear(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._events.clear()
            else:
                self._events.pop(key, None)


_windows = _Windows()

# The signed-in user a Gemini call is charged to; set per request by gemini_limits().
_gemini_user: ContextVar[str | None] = ContextVar("gemini_user", default=None)


def reset() -> None:
    """Forget every count (tests)."""
    _windows.clear()


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _enforce(key: str, limit: int, window: float, detail: str) -> None:
    if limit > 0:
        wait = _windows.hit(key, limit, window)
        if wait is not None:
            raise RateLimited(detail, wait)


def start_gemini_request(request: Request, user_id: int) -> str:
    """Per-minute limits per user and per IP, then mark the request's user so a cache miss is
    charged to the daily cap. Called by api_limits.gemini_limits (the FastAPI dependency; kept
    there so this module, which gemini.py imports, does not import auth)."""
    user_key = f"user:{user_id}"
    if LIMITS.enabled:
        _enforce(f"gemini-ip-min:{client_ip(request)}", LIMITS.gemini_ip_per_minute, MINUTE, TOO_MANY)
        _enforce(f"gemini-user-min:{user_key}", LIMITS.gemini_user_per_minute, MINUTE, TOO_MANY)
    _gemini_user.set(user_key)
    return user_key


def charge_gemini_call() -> None:
    """Called by gemini.cached_generate() just before a request goes to Gemini (a cache miss).
    No signed-in user in context (evals, scripts, warm-up) -> not counted."""
    user_key = _gemini_user.get()
    if user_key is None or not LIMITS.enabled:
        return
    daily_key = f"gemini-day:{user_key}"
    if LIMITS.gemini_daily_per_user > 0:
        wait = _windows.retry_after(daily_key, LIMITS.gemini_daily_per_user, DAY)
        if wait is not None:
            raise RateLimited(DAILY_CAP, wait)
    if LIMITS.gemini_daily_total > 0:
        _enforce("gemini-day:total", LIMITS.gemini_daily_total, DAY, DAILY_CAP)
    _windows.hit(daily_key, 10**9, DAY)  # count the call (the cap was checked above)


def gemini_calls_today(user_key: str) -> int:
    return _windows.count(f"gemini-day:{user_key}", DAY)


# --- login -----------------------------------------------------------------------------------------

def check_login_allowed(ip: str, username: str) -> None:
    """Before checking the password: attempts per IP per minute (all attempts count), and the
    username's recent failures (only failures count, so a user's own successful logins never
    lock them out)."""
    if not LIMITS.enabled:
        return
    _enforce(f"login-ip:{ip}", LIMITS.login_ip_per_minute, MINUTE, TOO_MANY_LOGINS)
    if LIMITS.login_failures_per_user > 0:
        wait = _windows.retry_after(f"login-fail:{username.lower()}", LIMITS.login_failures_per_user,
                                    LOGIN_FAILURE_WINDOW)
        if wait is not None:
            raise RateLimited(TOO_MANY_LOGINS, wait)


def record_login_failure(username: str) -> None:
    if LIMITS.enabled:
        _windows.hit(f"login-fail:{username.lower()}", 10**9, LOGIN_FAILURE_WINDOW)


def record_login_success(username: str) -> None:
    _windows.clear(f"login-fail:{username.lower()}")
