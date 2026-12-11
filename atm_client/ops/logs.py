from __future__ import annotations

import hashlib
import logging
import time
import uuid
from pathlib import Path

from atm_monitoring.protocol.messages import (
    LogAck,
    LogBegin,
    LogChunk,
    LogCommit,
    LogNak,
)
from atm_client.errors import OperationError
from atm_client.ops.base import OpsBase

logger = logging.getLogger(__name__)

SEVERITY_INFO = 0
SEVERITY_WARN = 1
SEVERITY_ERROR = 2


class LogOps(OpsBase):
    """Push diagnostic / application log files to the monitoring server."""

    def __init__(self, conn) -> None:
        super().__init__(conn)
        self.uploads_ok = 0
        self.uploads_fail = 0
        self.last_log_name: str | None = None

    def push_bytes(
        self,
        content: bytes,
        *,
        log_name: str,
        severity: int = SEVERITY_INFO,
        chunk_size: int | None = None,
    ) -> LogAck:
        size = chunk_size or self.conn.config.chunk_size
        upload_id = uuid.uuid4().hex[:12]
        chunks = _split(content, size)
        digest = hashlib.sha256(content).hexdigest()
        begin = self.conn.request(
            LogBegin(
                upload_id=upload_id,
                log_name=log_name[:96],
                total_chunks=len(chunks),
                total_bytes=len(content),
                content_sha256=digest,
                severity=severity,
            ),
            expect=(LogAck, LogNak),
        )
        if isinstance(begin, LogNak):
            self.uploads_fail += 1
            raise OperationError("log_begin", begin.reason, begin.reason_code)
        for idx, chunk in enumerate(chunks):
            resp = self.conn.request(
                LogChunk(upload_id=upload_id, chunk_index=idx, data=chunk),
                expect=(LogAck, LogNak),
            )
            if isinstance(resp, LogNak):
                self.uploads_fail += 1
                raise OperationError("log_chunk", resp.reason, resp.reason_code)
        commit = self.conn.request(
            LogCommit(upload_id=upload_id),
            expect=(LogAck, LogNak),
        )
        if isinstance(commit, LogNak):
            self.uploads_fail += 1
            raise OperationError("log_commit", commit.reason, commit.reason_code)
        assert isinstance(commit, LogAck)
        self.uploads_ok += 1
        self.last_log_name = log_name
        logger.info(
            "%s log uploaded name=%s sev=%s bytes=%s",
            self.atm_id,
            log_name,
            severity,
            len(content),
        )
        return commit

    def push_file(
        self,
        path: str | Path,
        *,
        severity: int = SEVERITY_INFO,
        chunk_size: int | None = None,
    ) -> LogAck:
        p = Path(path)
        return self.push_bytes(
            p.read_bytes(), log_name=p.name, severity=severity, chunk_size=chunk_size
        )

    def push_lines(
        self,
        lines: list[str],
        *,
        log_name: str | None = None,
        severity: int = SEVERITY_INFO,
    ) -> LogAck:
        name = log_name or f"{self.atm_id}-{int(time.time())}.log"
        body = "\n".join(lines) + "\n"
        return self.push_bytes(body.encode("utf-8"), log_name=name, severity=severity)

    def push_runtime_snapshot(self, extra: dict | None = None) -> LogAck:
        lines = [
            f"atm_id={self.atm_id}",
            f"atm_type={self.atm_type.name}",
            f"uptime={self.conn.uptime_sec}",
            f"session={self.conn.session_id}",
            f"seq={self.conn.seq}",
        ]
        if extra:
            for k, v in extra.items():
                lines.append(f"{k}={v}")
        return self.push_lines(lines, severity=SEVERITY_INFO)

    def snapshot(self) -> dict:
        return {
            "uploads_ok": self.uploads_ok,
            "uploads_fail": self.uploads_fail,
            "last_log_name": self.last_log_name,
        }


def _split(content: bytes, chunk_size: int) -> list[bytes]:
    if chunk_size < 1:
        raise ValueError("chunk_size must be >= 1")
    if not content:
        return [b""]
    return [content[i : i + chunk_size] for i in range(0, len(content), chunk_size)]
