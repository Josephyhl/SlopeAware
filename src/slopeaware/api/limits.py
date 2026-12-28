"""Request limits per client and endpoint group."""

import threading
import time
from collections import defaultdict, deque

from fastapi import Request

from .errors import ApiError

LIMITS = {
    "geocode": (20, 60),
    "suggest": (120, 60),
    "routes": (20, 60),
    "analysis": (6, 60),
    "estimate": (60, 60),
    "simulate": (12, 60),
}


class RateLimiter:
    """Sliding-window request counts per client and endpoint group."""

    def __init__(self, limits):
        self.limits, self.hits, self.lock = limits, defaultdict(deque), threading.Lock()

    def check(self, client, group):
        count, window = self.limits[group]
        now = time.monotonic()
        with self.lock:
            q = self.hits[(client, group)]
            while q and q[0] < now - window:
                q.popleft()
            if len(q) >= count:
                raise ApiError(429, "rate_limited", f"Too many {group} requests; try again soon")
            q.append(now)


def limit(request: Request, group):
    """Count one request against the application's limiter; ApiError 429 when over the limit."""
    client = request.client.host if request.client else "unknown"
    request.app.state.limiter.check(client, group)
