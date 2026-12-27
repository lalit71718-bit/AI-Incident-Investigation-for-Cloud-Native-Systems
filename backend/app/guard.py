"""Abuse controls for a publicly reachable deployment (AEGIS_PUBLIC=1).

Goal: strangers must not be able to drain the owner's free Gemini quota or fill the database.
- per-visitor and global rate limits on the endpoints that cost something,
- a daily cap on Gemini-backed runs (after it, runs are offline and labelled as such),
- the expensive evaluation endpoint is off,
- a request body size limit.
State is in memory (one process), which matches a single free-tier instance. A restart resets the rate windows;
the daily cap is counted from the database, so it survives restarts.
Per-visitor keys use X-Forwarded-For, which a client can forge, so the global limits are the real protection.
"""
from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque

from fastapi import Request


def _int(name: str, default: int) -> int:
    try:
        return max(0, int(os.environ.get(name, default)))
    except ValueError:
        return default


def is_public() -> bool:
    return os.environ.get("AEGIS_PUBLIC", "").strip().lower() in ("1", "true", "yes")


def daily_gemini_cap() -> int:
    return _int("AEGIS_GEMINI_DAILY_CAP", 100)


def max_body_bytes() -> int:
    return _int("AEGIS_MAX_BODY", 262144)


class RateLimiter:
    """Sliding window. check() returns 0 when allowed, else the seconds to wait."""

    MAX_KEYS = 20_000  # visitor addresses can be invented, so the memory for them is limited

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._ends: dict[str, float] = {}  # when the newest hit of a key stops counting
        self._tidied = 0.0
        self._lock = threading.Lock()

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()
            self._ends.clear()

    def check(self, key: str, limit: int, window_s: float = 60.0) -> int:
        now = time.monotonic()
        with self._lock:
            if key not in self._hits and len(self._hits) >= self.MAX_KEYS:
                if now - self._tidied >= 1:
                    self._tidied = now
                    for k in [k for k, end in self._ends.items() if end <= now]:
                        del self._hits[k], self._ends[k]
                if len(self._hits) >= self.MAX_KEYS:
                    key, limit = "overflow:" + key.split(":")[0], limit * 20  # new visitors share one limit until there is room; never no limit
            q = self._hits[key]
            while q and now - q[0] >= window_s:
                q.popleft()
            if limit and len(q) >= limit:
                return max(1, int(window_s - (now - q[0])) + 1)
            q.append(now)
            self._ends[key] = now + window_s
            return 0


limiter = RateLimiter()


def client_key(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for", "")
    first = xff.split(",")[0].strip() if xff else ""
    return first or (request.client.host if request.client else "unknown")


def check_rate(request: Request, bucket: str, per_visitor: int, global_limit: int, always: bool = False) -> int:
    """Returns 0 if allowed, else retry-after seconds. Enforced on a public deployment, or always when asked to."""
    if not always and not is_public():
        return 0
    wait = limiter.check(f"{bucket}:global", global_limit)
    if wait:
        return wait
    return limiter.check(f"{bucket}:{client_key(request)}", per_visitor)


def investigate_limits() -> tuple[int, int]:
    return _int("AEGIS_RATE_PER_MIN", 6), _int("AEGIS_GLOBAL_PER_MIN", 30)


def submit_limits() -> tuple[int, int]:
    return _int("AEGIS_SUBMIT_PER_MIN", 10), _int("AEGIS_GLOBAL_SUBMIT_PER_MIN", 60)
