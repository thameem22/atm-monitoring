"""Chunked upload assembly for EJ and diagnostic logs (sync, thread-safe)."""

from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass, field


@dataclass
class ChunkedUpload:
    upload_id: str
    kind: str  # ej | log
    total_chunks: int
    total_bytes: int
    content_sha256: str
    atm_id: str
    name: str = ""
    severity: int = 0
    chunks: dict[int, bytes] = field(default_factory=dict)

    def add_chunk(self, index: int, data: bytes) -> None:
        if index < 0 or index >= self.total_chunks:
            raise ValueError(f"chunk index out of range: {index}")
        self.chunks[index] = data

    def assemble(self) -> bytes:
        if len(self.chunks) != self.total_chunks:
            missing = sorted(set(range(self.total_chunks)) - set(self.chunks))
            raise ValueError(f"missing chunks: {missing[:8]}")
        blob = b"".join(self.chunks[i] for i in range(self.total_chunks))
        if len(blob) != self.total_bytes:
            raise ValueError(
                f"byte length mismatch: got {len(blob)} expected {self.total_bytes}"
            )
        digest = hashlib.sha256(blob).hexdigest()
        if digest != self.content_sha256:
            raise ValueError("sha256 mismatch")
        return blob


class UploadStore:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._items: dict[str, ChunkedUpload] = {}

    def begin(self, upload: ChunkedUpload) -> None:
        with self._lock:
            self._items[upload.upload_id] = upload

    def get(self, upload_id: str) -> ChunkedUpload | None:
        with self._lock:
            return self._items.get(upload_id)

    def pop(self, upload_id: str) -> ChunkedUpload | None:
        with self._lock:
            return self._items.pop(upload_id, None)

    def discard(self, upload_id: str) -> None:
        with self._lock:
            self._items.pop(upload_id, None)

    def active_count(self) -> int:
        with self._lock:
            return len(self._items)
