"""A small in-memory sliding-window rate limiter (single process, no Redis needed)."""

import threading
import time
from collections import deque


class RateLimiter:
    def __init__(self, limit: int, window_seconds: int):
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        hits = self._hits.setdefault(key, deque())
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        return hits

    def _gc(self, now: float) -> None:
        if len(self._hits) > 10_000:
            for key in list(self._hits):
                if not self._prune(key, now):
                    del self._hits[key]

    def hit(self, key: str) -> bool:
        """Record an attempt. Returns False if the key is over its limit."""
        now = time.monotonic()
        with self._lock:
            self._gc(now)
            hits = self._prune(key, now)
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True

    def is_blocked(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            return len(self._prune(key, now)) >= self.limit

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def retry_after(self, key: str) -> int:
        now = time.monotonic()
        with self._lock:
            hits = self._prune(key, now)
            if not hits:
                return 0
            return max(1, int(hits[0] + self.window - now))
