from __future__ import annotations

import hashlib
import logging
import uuid
from pathlib import Path

from atm_monitoring.protocol.messages import (
    EjAck,
    EjBegin,
    EjChunk,
    EjCommit,
    EjNak,
)
from atm_client.errors import OperationError
from atm_client.ops.base import OpsBase

logger = logging.getLogger(__name__)


class EjOps(OpsBase):
    """Push electronic journal files over the EJ TCP side channel."""

    def __init__(self, conn) -> None:
        super().__init__(conn)
        self.uploads_ok = 0
        self.uploads_fail = 0
        self.last_upload_id: str | None = None

    def push_bytes(
        self,
        content: bytes,
        *,
        filename: str = "ej.bin",
        chunk_size: int | None = None,
    ) -> EjAck:
        if self.conn.config.ej_endpoint is None:
            raise OperationError("ej", "this ATM type has no EJ channel", 403)
        self.conn.ensure_ej()
        size = chunk_size or self.conn.config.chunk_size
        upload_id = uuid.uuid4().hex[:12]
        chunks = _split(content, size)
        digest = hashlib.sha256(content).hexdigest()
        begin = self.conn.request(
            EjBegin(
                upload_id=upload_id,
                total_chunks=len(chunks),
                total_bytes=len(content),
                content_sha256=digest,
                filename=filename[:96],
            ),
            expect=(EjAck, EjNak),
            channel="ej",
        )
        if isinstance(begin, EjNak):
            self.uploads_fail += 1
            raise OperationError("ej_begin", begin.reason, begin.reason_code)
        for idx, chunk in enumerate(chunks):
            resp = self.conn.request(
                EjChunk(upload_id=upload_id, chunk_index=idx, data=chunk),
                expect=(EjAck, EjNak),
                channel="ej",
            )
            if isinstance(resp, EjNak):
                self.uploads_fail += 1
                raise OperationError("ej_chunk", resp.reason, resp.reason_code)
        commit = self.conn.request(
            EjCommit(upload_id=upload_id),
            expect=(EjAck, EjNak),
            channel="ej",
        )
        if isinstance(commit, EjNak):
            self.uploads_fail += 1
            raise OperationError("ej_commit", commit.reason, commit.reason_code)
        assert isinstance(commit, EjAck)
        self.uploads_ok += 1
        self.last_upload_id = upload_id
        logger.info(
            "%s EJ uploaded id=%s file=%s bytes=%s chunks=%s",
            self.atm_id,
            upload_id,
            filename,
            len(content),
            len(chunks),
        )
        return commit

    def push_file(self, path: str | Path, *, chunk_size: int | None = None) -> EjAck:
        p = Path(path)
        data = p.read_bytes()
        return self.push_bytes(data, filename=p.name, chunk_size=chunk_size)

    def push_text(self, text: str, *, filename: str = "ej.txt") -> EjAck:
        return self.push_bytes(text.encode("utf-8"), filename=filename)

    def snapshot(self) -> dict:
        return {
            "uploads_ok": self.uploads_ok,
            "uploads_fail": self.uploads_fail,
            "last_upload_id": self.last_upload_id,
        }


def _split(content: bytes, chunk_size: int) -> list[bytes]:
    if chunk_size < 1:
        raise ValueError("chunk_size must be >= 1")
    if not content:
        return [b""]
    return [content[i : i + chunk_size] for i in range(0, len(content), chunk_size)]
