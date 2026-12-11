from __future__ import annotations

from atm_monitoring.protocol.messages import (
    EjAck,
    EjBegin,
    EjChunk,
    EjCommit,
    EjNak,
    LogAck,
    LogBegin,
    LogChunk,
    LogCommit,
    LogNak,
    Message,
)
from atm_monitoring.server.uploads.chunked import ChunkedUpload, UploadStore
from atm_monitoring.state.registry import MonitorRegistry
from atm_monitoring.types import AtmType


def handle_ej(
    registry: MonitorRegistry,
    uploads: UploadStore,
    atm_id: str | None,
    atm_type: AtmType | None,
    channel: str,
    msg: EjBegin | EjChunk | EjCommit,
) -> Message:
    if channel == "primary" and atm_type == AtmType.DISPENSER:
        return EjNak(
            upload_id=getattr(msg, "upload_id", ""),
            reason_code=403,
            reason="dispenser has no EJ channel",
        )
    if isinstance(msg, EjBegin):
        if not atm_id:
            return EjNak(upload_id=msg.upload_id, reason_code=401, reason="not logged in")
        uploads.begin(
            ChunkedUpload(
                upload_id=msg.upload_id,
                kind="ej",
                total_chunks=msg.total_chunks,
                total_bytes=msg.total_bytes,
                content_sha256=msg.content_sha256,
                atm_id=atm_id,
                name=msg.filename,
            )
        )
        return EjAck(upload_id=msg.upload_id, status="partial")
    if isinstance(msg, EjChunk):
        upload = uploads.get(msg.upload_id)
        if not upload or upload.kind != "ej":
            return EjNak(upload_id=msg.upload_id, reason_code=404, reason="unknown upload")
        try:
            upload.add_chunk(msg.chunk_index, msg.data)
        except ValueError as exc:
            return EjNak(upload_id=msg.upload_id, reason_code=422, reason=str(exc))
        return EjAck(upload_id=msg.upload_id, status="partial")
    # commit
    upload = uploads.get(msg.upload_id)
    if not upload or upload.kind != "ej":
        return EjNak(upload_id=msg.upload_id, reason_code=404, reason="unknown upload")
    try:
        blob = upload.assemble()
    except ValueError as exc:
        return EjNak(upload_id=msg.upload_id, reason_code=409, reason=str(exc))
    uploads.pop(msg.upload_id)
    if upload.atm_id:
        registry.store_ej(
            upload.atm_id,
            upload_id=upload.upload_id,
            filename=upload.name or "ej.bin",
            sha256=upload.content_sha256,
            size=len(blob),
        )
    return EjAck(upload_id=msg.upload_id, status="accepted")


def handle_log(
    registry: MonitorRegistry,
    uploads: UploadStore,
    atm_id: str | None,
    msg: LogBegin | LogChunk | LogCommit,
) -> Message:
    if isinstance(msg, LogBegin):
        if not atm_id:
            return LogNak(upload_id=msg.upload_id, reason_code=401, reason="not logged in")
        if not msg.log_name:
            return LogNak(upload_id=msg.upload_id, reason_code=422, reason="log_name required")
        uploads.begin(
            ChunkedUpload(
                upload_id=msg.upload_id,
                kind="log",
                total_chunks=msg.total_chunks,
                total_bytes=msg.total_bytes,
                content_sha256=msg.content_sha256,
                atm_id=atm_id,
                name=msg.log_name,
                severity=msg.severity,
            )
        )
        return LogAck(upload_id=msg.upload_id, status="partial")
    if isinstance(msg, LogChunk):
        upload = uploads.get(msg.upload_id)
        if not upload or upload.kind != "log":
            return LogNak(upload_id=msg.upload_id, reason_code=404, reason="unknown upload")
        try:
            upload.add_chunk(msg.chunk_index, msg.data)
        except ValueError as exc:
            return LogNak(upload_id=msg.upload_id, reason_code=422, reason=str(exc))
        return LogAck(upload_id=msg.upload_id, status="partial")
    upload = uploads.get(msg.upload_id)
    if not upload or upload.kind != "log":
        return LogNak(upload_id=msg.upload_id, reason_code=404, reason="unknown upload")
    try:
        blob = upload.assemble()
    except ValueError as exc:
        return LogNak(upload_id=msg.upload_id, reason_code=409, reason=str(exc))
    uploads.pop(msg.upload_id)
    if upload.atm_id:
        registry.store_log(
            upload.atm_id,
            upload_id=upload.upload_id,
            log_name=upload.name,
            sha256=upload.content_sha256,
            size=len(blob),
            severity=upload.severity,
        )
    return LogAck(upload_id=msg.upload_id, status="accepted")
