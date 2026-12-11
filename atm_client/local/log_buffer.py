"""Ring buffer of log lines ready for sync upload."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field


@dataclass
class LogBuffer:
    atm_id: str
    capacity: int = 2000
    _lines: list[str] = field(default_factory=list)
    _lock: threading.RLock = field(default_factory=threading.RLock)

    def info(self, message: str) -> None:
        self._append("INFO", message)

    def warn(self, message: str) -> None:
        self._append("WARN", message)

    def error(self, message: str) -> None:
        self._append("ERROR", message)

    def _append(self, level: str, message: str) -> None:
        line = f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {self.atm_id} {level} {message}"
        with self._lock:
            self._lines.append(line)
            if len(self._lines) > self.capacity:
                self._lines = self._lines[-self.capacity :]

    def drain(self) -> list[str]:
        with self._lock:
            lines = list(self._lines)
            self._lines.clear()
            return lines

    def peek(self) -> list[str]:
        with self._lock:
            return list(self._lines)

    def render(self, *, drain: bool = False) -> bytes:
        lines = self.drain() if drain else self.peek()
        return ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8")

    def __len__(self) -> int:
        with self._lock:
            return len(self._lines)
