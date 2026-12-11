"""In-process rate limits for the public demo (cost protection, not a security boundary).

Cloud Run is deployed with a small max-instances value, so per-process limits bound the
total LLM spend. Client IPs come from the first X-Forwarded-For entry set by Google's
front end, falling back to the socket address.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from datetime import datetime, timezone

from fastapi import Request

from app.core.config import Settings
from app.core.errors import RateLimited


def client_ip(request: Request, trusted_hops: int = 1) -> str:
    """The client address as seen by our own front end.

    Clients can send any X-Forwarded-For value; proxies append to it. So only the entry added
    by the nearest trusted proxy (counted from the right) is used, never the leftmost one.
    """
    entries = [e.strip() for e in request.headers.get("x-forwarded-for", "").split(",") if e.strip()]
    if entries and trusted_hops > 0:
        return entries[-min(trusted_hops, len(entries))]
    return request.client.host if request.client else "unknown"


class SlidingWindowLimiter:
    def __init__(self, limit: int, window_seconds: float) -> None:
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        hits = self._hits[key]
        while hits and now - hits[0] > self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            retry = int(self.window - (now - hits[0])) + 1
            raise RateLimited(f"Rate limit reached; try again in about {retry} seconds.")
        hits.append(now)


class DailyCap:
    def __init__(self, limit: int) -> None:
        self.limit = limit
        self._day = ""
        self._count = 0

    def check(self) -> None:
        today = datetime.now(timezone.utc).date().isoformat()
        if today != self._day:
            self._day, self._count = today, 0
        if self._count >= self.limit:
            raise RateLimited("The demo's daily budget for agent runs is used up; deterministic mode is still available.")
        self._count += 1


class RateLimits:
    def __init__(self, settings: Settings) -> None:
        self.enabled = settings.rate_limit_enabled
        self.trusted_hops = settings.rate_limit_trusted_proxy_hops
        self.agent = SlidingWindowLimiter(settings.rate_limit_agent_per_hour, 3600)
        self.agent_daily = DailyCap(settings.rate_limit_agent_daily_global)
        self.deterministic = SlidingWindowLimiter(settings.rate_limit_deterministic_per_minute, 60)

    def check(self, request: Request, mode: str) -> None:
        if not self.enabled:
            return
        ip = client_ip(request, self.trusted_hops)
        if mode == "agent":
            self.agent.check(ip)
            self.agent_daily.check()
        else:
            self.deterministic.check(ip)
