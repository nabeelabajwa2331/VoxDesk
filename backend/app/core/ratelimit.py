"""Simple in-memory rate limits for sign-in, sign-up and email links.

A sliding window per key (e.g. "login:<ip>" and "login:<email>"). Counts live in this
process's memory, which is right for a single API server; several servers would need a
shared store such as Redis.
"""

import math
import threading
import time
from collections import defaultdict, deque

from app.api.errors import ApiError

_hits: dict[str, deque[float]] = defaultdict(deque)
_lock = threading.Lock()


def hit(key: str, limit: int, window_seconds: int) -> None:
    """Record one attempt; raise 429 once `limit` attempts happened within the window."""
    now = time.monotonic()
    with _lock:
        q = _hits[key]
        while q and now - q[0] > window_seconds:
            q.popleft()
        if len(q) >= limit:
            minutes = max(1, math.ceil((window_seconds - (now - q[0])) / 60))
            raise ApiError(429, "RATE_LIMITED", f"Too many attempts. Try again in {minutes} minute{'s' if minutes > 1 else ''}.")
        q.append(now)


def check(*keys: str, limit: int, window_seconds: int) -> None:
    for key in keys:
        hit(key, limit, window_seconds)


def reset() -> None:
    """Forget every count (tests)."""
    with _lock:
        _hits.clear()
