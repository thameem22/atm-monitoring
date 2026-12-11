"""Local heuristics that decide when to emit fraud reports."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from dataclasses import dataclass, field


@dataclass
class LocalFraudDetector:
    """Track denied withdraws / rapid attempts and suggest fraud categories."""

    window_sec: float = 120.0
    deny_threshold: int = 3
    rapid_threshold: int = 5
    _denies: dict[str, deque[float]] = field(default_factory=lambda: defaultdict(deque))
    _attempts: deque[float] = field(default_factory=deque)

    def note_denied(self, pan_last4: str) -> str | None:
        now = time.time()
        q = self._denies[pan_last4]
        q.append(now)
        self._trim(q, now)
        if len(q) >= self.deny_threshold:
            return (
                f"pan={pan_last4} denied {len(q)} times in {self.window_sec:.0f}s window"
            )
        return None

    def note_attempt(self) -> str | None:
        now = time.time()
        self._attempts.append(now)
        self._trim(self._attempts, now)
        if len(self._attempts) >= self.rapid_threshold:
            return f"rapid attempts={len(self._attempts)} in {self.window_sec:.0f}s"
        return None

    def _trim(self, q: deque[float], now: float) -> None:
        while q and now - q[0] > self.window_sec:
            q.popleft()
