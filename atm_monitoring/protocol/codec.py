from __future__ import annotations

import struct

from atm_monitoring.protocol.constants import MAX_CHUNK_BYTES
from atm_monitoring.protocol.messages import (
    AdminAck,
    AdminNak,
    AdminReq,
    Alert,
    AlertAck,
    DispenseAck,
    DispenseNak,
    DispenseReq,
    EjAck,
    EjBegin,
    EjChunk,
    EjCommit,
    EjNak,
    FraudAck,
    FraudNak,
    FraudReport,
    Heartbeat,
    HeartbeatAck,
    LogAck,
    LogBegin,
    LogChunk,
    LogCommit,
    LogNak,
    Login,
    LoginAck,
    LoginNak,
    Logout,
    Message,
    MsgType,
    StatusReq,
    StatusRsp,
    WithdrawAck,
    WithdrawNak,
    WithdrawReq,
    message_type_of,
)


def _pack_str(value: str, max_len: int = 64) -> bytes:
    raw = value.encode("utf-8")[:max_len]
    return bytes([len(raw)]) + raw


def _unpack_str(buf: bytes, offset: int) -> tuple[str, int]:
    n = buf[offset]
    start = offset + 1
    end = start + n
    return buf[start:end].decode("utf-8"), end


def _pack_notes(notes: tuple[int, ...]) -> bytes:
    if len(notes) > 8:
        raise ValueError("too many cassette slots")
    out = bytes([len(notes)])
    for n in notes:
        out += struct.pack("!H", int(n))
    return out


def _unpack_notes(buf: bytes, offset: int) -> tuple[tuple[int, ...], int]:
    count = buf[offset]
    offset += 1
    notes = []
    for _ in range(count):
        (n,) = struct.unpack_from("!H", buf, offset)
        notes.append(n)
        offset += 2
    return tuple(notes), offset


def _pack_sha(hex_digest: str) -> bytes:
    raw = bytes.fromhex(hex_digest) if len(hex_digest) == 64 else b"\x00" * 32
    return (raw + b"\x00" * 32)[:32]


def encode_body(msg: Message) -> bytes:
    if isinstance(msg, Login):
        return (
            _pack_str(msg.atm_id)
            + bytes([msg.atm_type & 0xFF, msg.cassette_slots & 0xFF])
            + struct.pack("!I", msg.resume_seq)
        )
    if isinstance(msg, LoginAck):
        return _pack_str(msg.session_id) + struct.pack("!IQ", msg.next_seq, msg.server_time)
    if isinstance(msg, LoginNak):
        return struct.pack("!H", msg.reason_code) + _pack_str(msg.reason, 120)
    if isinstance(msg, Heartbeat):
        return struct.pack("!III", msg.seq, msg.uptime_sec, msg.cpu_load_pct)
    if isinstance(msg, HeartbeatAck):
        return struct.pack("!IQ", msg.seq, msg.server_time)
    if isinstance(msg, Logout):
        return struct.pack("!H", msg.reason_code)
    if isinstance(msg, DispenseReq):
        return _pack_str(msg.req_id) + _pack_notes(msg.amounts) + struct.pack("!I", msg.seq)
    if isinstance(msg, DispenseAck):
        return _pack_str(msg.req_id) + struct.pack("!I", msg.seq) + _pack_notes(msg.remaining)
    if isinstance(msg, DispenseNak):
        return (
            _pack_str(msg.req_id)
            + struct.pack("!IH", msg.seq, msg.reason_code)
            + _pack_str(msg.reason, 120)
        )
    if isinstance(msg, WithdrawReq):
        return (
            _pack_str(msg.req_id)
            + _pack_str(msg.card_pan_last4, 4)
            + struct.pack("!QI", msg.amount_cents, msg.seq)
        )
    if isinstance(msg, WithdrawAck):
        return (
            _pack_str(msg.req_id)
            + struct.pack("!I", msg.seq)
            + _pack_str(msg.auth_code, 16)
            + _pack_notes(msg.dispense_plan)
        )
    if isinstance(msg, WithdrawNak):
        return (
            _pack_str(msg.req_id)
            + struct.pack("!IH", msg.seq, msg.reason_code)
            + _pack_str(msg.reason, 120)
        )
    if isinstance(msg, EjBegin):
        return (
            _pack_str(msg.upload_id)
            + _pack_str(msg.filename, 96)
            + struct.pack("!II", msg.total_chunks, msg.total_bytes)
            + _pack_sha(msg.content_sha256)
        )
    if isinstance(msg, EjChunk):
        data = msg.data
        if len(data) > MAX_CHUNK_BYTES:
            raise ValueError("EJ chunk too large")
        return _pack_str(msg.upload_id) + struct.pack("!IH", msg.chunk_index, len(data)) + data
    if isinstance(msg, EjCommit):
        return _pack_str(msg.upload_id)
    if isinstance(msg, EjAck):
        return _pack_str(msg.upload_id) + _pack_str(msg.status, 16)
    if isinstance(msg, EjNak):
        return (
            _pack_str(msg.upload_id)
            + struct.pack("!H", msg.reason_code)
            + _pack_str(msg.reason, 120)
        )
    if isinstance(msg, StatusReq):
        return struct.pack("!IB", msg.seq, msg.detail_level & 0xFF)
    if isinstance(msg, StatusRsp):
        flags = (1 if msg.online else 0) | ((1 if msg.locked else 0) << 1)
        return (
            _pack_str(msg.atm_id)
            + bytes([msg.atm_type & 0xFF, flags, msg.mode & 0xFF])
            + _pack_notes(msg.cassette)
            + struct.pack(
                "!IIIIII",
                msg.seq,
                msg.alert_count,
                msg.fraud_count,
                msg.ej_uploads,
                msg.log_uploads,
                0,
            )
        )
    if isinstance(msg, Alert):
        return (
            _pack_str(msg.atm_id)
            + struct.pack("!HI", msg.code, msg.seq)
            + _pack_str(msg.message, 120)
        )
    if isinstance(msg, AlertAck):
        return struct.pack("!I", msg.seq)
    if isinstance(msg, LogBegin):
        return (
            _pack_str(msg.upload_id)
            + _pack_str(msg.log_name, 96)
            + struct.pack("!IIB", msg.total_chunks, msg.total_bytes, msg.severity & 0xFF)
            + _pack_sha(msg.content_sha256)
        )
    if isinstance(msg, LogChunk):
        data = msg.data
        if len(data) > MAX_CHUNK_BYTES:
            raise ValueError("log chunk too large")
        return _pack_str(msg.upload_id) + struct.pack("!IH", msg.chunk_index, len(data)) + data
    if isinstance(msg, LogCommit):
        return _pack_str(msg.upload_id)
    if isinstance(msg, LogAck):
        return _pack_str(msg.upload_id) + _pack_str(msg.status, 16)
    if isinstance(msg, LogNak):
        return (
            _pack_str(msg.upload_id)
            + struct.pack("!H", msg.reason_code)
            + _pack_str(msg.reason, 120)
        )
    if isinstance(msg, AdminReq):
        return (
            _pack_str(msg.req_id)
            + struct.pack("!HI", msg.opcode, msg.seq)
            + _pack_str(msg.payload, 200)
        )
    if isinstance(msg, AdminAck):
        return (
            _pack_str(msg.req_id)
            + struct.pack("!HI", msg.opcode, msg.seq)
            + _pack_str(msg.result, 64)
        )
    if isinstance(msg, AdminNak):
        return (
            _pack_str(msg.req_id)
            + struct.pack("!HIH", msg.opcode, msg.seq, msg.reason_code)
            + _pack_str(msg.reason, 120)
        )
    if isinstance(msg, FraudReport):
        return (
            _pack_str(msg.report_id)
            + struct.pack("!HBI", msg.category, msg.severity & 0xFF, msg.seq)
            + _pack_str(msg.detail, 200)
            + _pack_str(msg.related_pan_last4, 4)
            + _pack_str(msg.evidence_ref, 64)
        )
    if isinstance(msg, FraudAck):
        return (
            _pack_str(msg.report_id)
            + struct.pack("!I", msg.seq)
            + _pack_str(msg.case_id, 32)
            + _pack_str(msg.action, 32)
        )
    if isinstance(msg, FraudNak):
        return (
            _pack_str(msg.report_id)
            + struct.pack("!IH", msg.seq, msg.reason_code)
            + _pack_str(msg.reason, 120)
        )
    raise TypeError(f"Unsupported message: {type(msg)!r}")


def decode_body(msg_type: MsgType, body: bytes) -> Message:
    if msg_type == MsgType.LOGIN:
        atm_id, o = _unpack_str(body, 0)
        atm_type = body[o]
        slots = body[o + 1]
        (resume_seq,) = struct.unpack_from("!I", body, o + 2)
        return Login(atm_id=atm_id, atm_type=atm_type, resume_seq=resume_seq, cassette_slots=slots)
    if msg_type == MsgType.LOGIN_ACK:
        session_id, o = _unpack_str(body, 0)
        next_seq, server_time = struct.unpack_from("!IQ", body, o)
        return LoginAck(session_id=session_id, next_seq=next_seq, server_time=server_time)
    if msg_type == MsgType.LOGIN_NAK:
        (code,) = struct.unpack_from("!H", body, 0)
        reason, _ = _unpack_str(body, 2)
        return LoginNak(reason_code=code, reason=reason)
    if msg_type == MsgType.HEARTBEAT:
        seq, uptime, cpu = struct.unpack_from("!III", body, 0)
        return Heartbeat(seq=seq, uptime_sec=uptime, cpu_load_pct=cpu)
    if msg_type == MsgType.HEARTBEAT_ACK:
        seq, server_time = struct.unpack_from("!IQ", body, 0)
        return HeartbeatAck(seq=seq, server_time=server_time)
    if msg_type == MsgType.LOGOUT:
        (code,) = struct.unpack_from("!H", body, 0)
        return Logout(reason_code=code)
    if msg_type == MsgType.DISPENSE_REQ:
        req_id, o = _unpack_str(body, 0)
        amounts, o = _unpack_notes(body, o)
        (seq,) = struct.unpack_from("!I", body, o)
        return DispenseReq(req_id=req_id, amounts=amounts, seq=seq)
    if msg_type == MsgType.DISPENSE_ACK:
        req_id, o = _unpack_str(body, 0)
        (seq,) = struct.unpack_from("!I", body, o)
        remaining, _ = _unpack_notes(body, o + 4)
        return DispenseAck(req_id=req_id, seq=seq, remaining=remaining)
    if msg_type == MsgType.DISPENSE_NAK:
        req_id, o = _unpack_str(body, 0)
        seq, code = struct.unpack_from("!IH", body, o)
        reason, _ = _unpack_str(body, o + 6)
        return DispenseNak(req_id=req_id, seq=seq, reason_code=code, reason=reason)
    if msg_type == MsgType.WITHDRAW_REQ:
        req_id, o = _unpack_str(body, 0)
        pan, o = _unpack_str(body, o)
        amount_cents, seq = struct.unpack_from("!QI", body, o)
        return WithdrawReq(req_id=req_id, card_pan_last4=pan, amount_cents=amount_cents, seq=seq)
    if msg_type == MsgType.WITHDRAW_ACK:
        req_id, o = _unpack_str(body, 0)
        (seq,) = struct.unpack_from("!I", body, o)
        auth, o2 = _unpack_str(body, o + 4)
        plan, _ = _unpack_notes(body, o2)
        return WithdrawAck(req_id=req_id, seq=seq, auth_code=auth, dispense_plan=plan)
    if msg_type == MsgType.WITHDRAW_NAK:
        req_id, o = _unpack_str(body, 0)
        seq, code = struct.unpack_from("!IH", body, o)
        reason, _ = _unpack_str(body, o + 6)
        return WithdrawNak(req_id=req_id, seq=seq, reason_code=code, reason=reason)
    if msg_type == MsgType.EJ_BEGIN:
        upload_id, o = _unpack_str(body, 0)
        filename, o = _unpack_str(body, o)
        total_chunks, total_bytes = struct.unpack_from("!II", body, o)
        sha = body[o + 8 : o + 40].hex()
        return EjBegin(
            upload_id=upload_id,
            total_chunks=total_chunks,
            total_bytes=total_bytes,
            content_sha256=sha,
            filename=filename,
        )
    if msg_type == MsgType.EJ_CHUNK:
        upload_id, o = _unpack_str(body, 0)
        chunk_index, data_len = struct.unpack_from("!IH", body, o)
        start = o + 6
        return EjChunk(upload_id=upload_id, chunk_index=chunk_index, data=body[start : start + data_len])
    if msg_type == MsgType.EJ_COMMIT:
        upload_id, _ = _unpack_str(body, 0)
        return EjCommit(upload_id=upload_id)
    if msg_type == MsgType.EJ_ACK:
        upload_id, o = _unpack_str(body, 0)
        status, _ = _unpack_str(body, o)
        return EjAck(upload_id=upload_id, status=status)
    if msg_type == MsgType.EJ_NAK:
        upload_id, o = _unpack_str(body, 0)
        (code,) = struct.unpack_from("!H", body, o)
        reason, _ = _unpack_str(body, o + 2)
        return EjNak(upload_id=upload_id, reason_code=code, reason=reason)
    if msg_type == MsgType.STATUS_REQ:
        seq, detail = struct.unpack_from("!IB", body, 0)
        return StatusReq(seq=seq, detail_level=detail)
    if msg_type == MsgType.STATUS_RSP:
        atm_id, o = _unpack_str(body, 0)
        atm_type = body[o]
        flags = body[o + 1]
        mode = body[o + 2]
        cassette, o2 = _unpack_notes(body, o + 3)
        seq, alerts, frauds, ejs, logs, _pad = struct.unpack_from("!IIIIII", body, o2)
        return StatusRsp(
            atm_id=atm_id,
            atm_type=atm_type,
            cassette=cassette,
            online=bool(flags & 1),
            locked=bool(flags & 2),
            mode=mode,
            seq=seq,
            alert_count=alerts,
            fraud_count=frauds,
            ej_uploads=ejs,
            log_uploads=logs,
        )
    if msg_type == MsgType.ALERT:
        atm_id, o = _unpack_str(body, 0)
        code, seq = struct.unpack_from("!HI", body, o)
        message, _ = _unpack_str(body, o + 6)
        return Alert(atm_id=atm_id, code=code, message=message, seq=seq)
    if msg_type == MsgType.ALERT_ACK:
        (seq,) = struct.unpack_from("!I", body, 0)
        return AlertAck(seq=seq)
    if msg_type == MsgType.LOG_BEGIN:
        upload_id, o = _unpack_str(body, 0)
        log_name, o = _unpack_str(body, o)
        total_chunks, total_bytes, severity = struct.unpack_from("!IIB", body, o)
        sha = body[o + 9 : o + 41].hex()
        return LogBegin(
            upload_id=upload_id,
            log_name=log_name,
            total_chunks=total_chunks,
            total_bytes=total_bytes,
            content_sha256=sha,
            severity=severity,
        )
    if msg_type == MsgType.LOG_CHUNK:
        upload_id, o = _unpack_str(body, 0)
        chunk_index, data_len = struct.unpack_from("!IH", body, o)
        start = o + 6
        return LogChunk(
            upload_id=upload_id, chunk_index=chunk_index, data=body[start : start + data_len]
        )
    if msg_type == MsgType.LOG_COMMIT:
        upload_id, _ = _unpack_str(body, 0)
        return LogCommit(upload_id=upload_id)
    if msg_type == MsgType.LOG_ACK:
        upload_id, o = _unpack_str(body, 0)
        status, _ = _unpack_str(body, o)
        return LogAck(upload_id=upload_id, status=status)
    if msg_type == MsgType.LOG_NAK:
        upload_id, o = _unpack_str(body, 0)
        (code,) = struct.unpack_from("!H", body, o)
        reason, _ = _unpack_str(body, o + 2)
        return LogNak(upload_id=upload_id, reason_code=code, reason=reason)
    if msg_type == MsgType.ADMIN_REQ:
        req_id, o = _unpack_str(body, 0)
        opcode, seq = struct.unpack_from("!HI", body, o)
        payload, _ = _unpack_str(body, o + 6)
        return AdminReq(req_id=req_id, opcode=opcode, seq=seq, payload=payload)
    if msg_type == MsgType.ADMIN_ACK:
        req_id, o = _unpack_str(body, 0)
        opcode, seq = struct.unpack_from("!HI", body, o)
        result, _ = _unpack_str(body, o + 6)
        return AdminAck(req_id=req_id, opcode=opcode, seq=seq, result=result)
    if msg_type == MsgType.ADMIN_NAK:
        req_id, o = _unpack_str(body, 0)
        opcode, seq, code = struct.unpack_from("!HIH", body, o)
        reason, _ = _unpack_str(body, o + 8)
        return AdminNak(req_id=req_id, opcode=opcode, seq=seq, reason_code=code, reason=reason)
    if msg_type == MsgType.FRAUD_REPORT:
        report_id, o = _unpack_str(body, 0)
        category, severity, seq = struct.unpack_from("!HBI", body, o)
        detail, o2 = _unpack_str(body, o + 7)
        pan, o3 = _unpack_str(body, o2)
        evidence, _ = _unpack_str(body, o3)
        return FraudReport(
            report_id=report_id,
            category=category,
            severity=severity,
            detail=detail,
            seq=seq,
            related_pan_last4=pan,
            evidence_ref=evidence,
        )
    if msg_type == MsgType.FRAUD_ACK:
        report_id, o = _unpack_str(body, 0)
        (seq,) = struct.unpack_from("!I", body, o)
        case_id, o2 = _unpack_str(body, o + 4)
        action, _ = _unpack_str(body, o2)
        return FraudAck(report_id=report_id, seq=seq, case_id=case_id, action=action)
    if msg_type == MsgType.FRAUD_NAK:
        report_id, o = _unpack_str(body, 0)
        seq, code = struct.unpack_from("!IH", body, o)
        reason, _ = _unpack_str(body, o + 6)
        return FraudNak(report_id=report_id, seq=seq, reason_code=code, reason=reason)
    raise ValueError(f"Unknown message type: {msg_type}")


def encode_message(msg: Message) -> bytes:
    msg_type = message_type_of(msg)
    body = encode_body(msg)
    return struct.pack("!IB", 1 + len(body), int(msg_type)) + body


def decode_message(frame_without_length: bytes) -> Message:
    if not frame_without_length:
        raise ValueError("empty frame")
    msg_type = MsgType(frame_without_length[0])
    return decode_body(msg_type, frame_without_length[1:])


class FrameCodec:
    """Byte-buffer framer for tests / stream adapters (still sync-oriented)."""

    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, data: bytes) -> list[Message]:
        self._buf.extend(data)
        out: list[Message] = []
        while True:
            if len(self._buf) < 4:
                break
            (length,) = struct.unpack_from("!I", self._buf, 0)
            if length < 1 or length > 1_000_000:
                raise ValueError(f"invalid frame length {length}")
            if len(self._buf) < 4 + length:
                break
            payload = bytes(self._buf[4 : 4 + length])
            del self._buf[: 4 + length]
            out.append(decode_message(payload))
        return out

    def reset(self) -> None:
        self._buf.clear()
