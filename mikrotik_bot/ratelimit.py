"""A sliding-window limit of requests per user."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Callable

WINDOW_SECONDS = 60


class UserRateLimiter:
    def __init__(self, max_requests: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.max_requests = max_requests
        self._clock = clock
        self._hits: dict[int, deque[float]] = defaultdict(deque)

    def _trim(self, user_id: int) -> deque[float]:
        hits, now = self._hits[user_id], self._clock()
        while hits and now - hits[0] >= WINDOW_SECONDS:
            hits.popleft()
        return hits

    def allow(self, user_id: int) -> bool:
        hits = self._trim(user_id)
        if len(hits) >= self.max_requests:
            return False
        hits.append(self._clock())
        return True

    def usage(self, user_id: int) -> tuple[int, int, int]:
        """(used, limit, seconds until the oldest request leaves the window)"""
        hits = self._trim(user_id)
        reset = int(WINDOW_SECONDS - (self._clock() - hits[0])) + 1 if hits else 0
        return len(hits), self.max_requests, reset
