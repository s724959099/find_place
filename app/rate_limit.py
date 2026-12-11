"""In-memory sliding-window limiter: at most ``limit()`` hits per key in the last 60 seconds.

Good enough for a single-process demo; a multi-instance deployment would move this to Redis.
"""

import math
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

WINDOW_SECONDS = 60.0

MAX_TRACKED_KEYS = 10_000


class RateLimiter:
    def __init__(self, limit: Callable[[], int], clock: Callable[[], float] = time.monotonic):
        self._limit = limit
        self._clock = clock
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str) -> int | None:
        """Record a hit. Returns None if allowed, else seconds until the next hit is allowed."""
        now = self._clock()
        with self._lock:
            if len(self._hits) > MAX_TRACKED_KEYS:
                self._forget_idle(now)
            hits = self._hits[key]
            while hits and now - hits[0] >= WINDOW_SECONDS:
                hits.popleft()
            if len(hits) >= self._limit():
                return max(1, math.ceil(WINDOW_SECONDS - (now - hits[0])))
            hits.append(now)
            return None

    def _forget_idle(self, now: float) -> None:
        """Drop keys with no hit inside the window, so random usernames cannot grow memory."""
        for key in [k for k, h in self._hits.items() if not h or now - h[-1] >= WINDOW_SECONDS]:
            del self._hits[key]
