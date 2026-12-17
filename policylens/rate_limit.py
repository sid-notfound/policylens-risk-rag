from __future__ import annotations

import time
from collections import defaultdict, deque


class HourlyLimiter:
    def __init__(self, limit: int):
        self.limit = limit
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.time()
        window = self.hits[key]
        while window and now - window[0] > 3600:
            window.popleft()
        if len(window) >= self.limit:
            return False
        window.append(now)
        return True
