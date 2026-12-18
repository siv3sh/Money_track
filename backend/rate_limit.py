"""Simple in-memory sliding-window rate limits for auth endpoints."""

from __future__ import annotations

import time
from collections import deque
from threading import Lock

from fastapi import HTTPException, Request

_lock = Lock()
_hits: dict[str, deque[float]] = {}
# Hard cap so a flood of distinct keys can't grow memory without bound.
_MAX_KEYS = 50_000
_last_prune = 0.0


def client_ip(request: Request) -> str:
    """Best-effort client IP behind a single trusted proxy (Render, Vercel).

    The proxy appends the address it saw to X-Forwarded-For, so the right-most
    entry is the one the client can't forge. Left-most entries are client-supplied.
    """
    hops = [h.strip() for h in (request.headers.get("x-forwarded-for") or "").split(",") if h.strip()]
    if hops:
        return hops[-1]
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _prune(now: float, window_sec: int) -> None:
    global _last_prune
    if now - _last_prune < 5:
        return
    _last_prune = now
    cutoff = now - window_sec
    for k in [k for k, q in _hits.items() if not q or q[-1] < cutoff]:
        del _hits[k]


def enforce_rate_limit(
    request: Request,
    *,
    bucket: str,
    limit: int,
    window_sec: int = 60,
    key: str | None = None,
) -> None:
    """Raise 429 if more than `limit` hits for this bucket within the window.

    Keyed by client IP unless `key` is given (e.g. a normalized email, so one
    account can't be brute-forced from many IPs).
    """
    hit_key = f"{bucket}:{key if key is not None else client_ip(request)}"
    now = time.monotonic()
    with _lock:
        if len(_hits) >= _MAX_KEYS:
            _prune(now, window_sec)
        q = _hits.get(hit_key)
        if q is None:
            q = _hits[hit_key] = deque()
        cutoff = now - window_sec
        while q and q[0] < cutoff:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(
                status_code=429,
                detail="Too many attempts — wait a minute and try again",
            )
        q.append(now)
