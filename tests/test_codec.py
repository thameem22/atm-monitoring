from __future__ import annotations

from atm_monitoring.protocol.codec import FrameCodec, decode_message, encode_message
from atm_monitoring.protocol.messages import (
    AdminReq,
    Alert,
    DispenseReq,
    FraudReport,
    Heartbeat,
    LogBegin,
    Login,
    LoginAck,
    StatusRsp,
    WithdrawReq,
)


def test_roundtrip_login() -> None:
    msg = Login(atm_id="ATM001", atm_type=1, resume_seq=7, cassette_slots=4)
    frame = encode_message(msg)
    out = FrameCodec().feed(frame)
    assert len(out) == 1
    got = out[0]
    assert isinstance(got, Login)
    assert got.atm_id == "ATM001"
    assert got.resume_seq == 7


def test_fragmented_frames() -> None:
    a = encode_message(Heartbeat(seq=1, uptime_sec=10, cpu_load_pct=5))
    b = encode_message(Heartbeat(seq=2, uptime_sec=11, cpu_load_pct=6))
    blob = a + b
    codec = FrameCodec()
    mid = len(blob) // 2
    msgs = codec.feed(blob[:mid]) + codec.feed(blob[mid:])
    assert [m.seq for m in msgs] == [1, 2]  # type: ignore[attr-defined]


def test_new_message_families_roundtrip() -> None:
    samples = [
        DispenseReq(req_id="r1", amounts=(1, 2, 0, 0), seq=9),
        WithdrawReq(req_id="r2", card_pan_last4="9999", amount_cents=2000, seq=10),
        Alert(atm_id="A", code=7, message="jam", seq=3),
        StatusRsp(
            atm_id="A",
            atm_type=2,
            cassette=(10, 20),
            online=True,
            locked=False,
            mode=0,
            seq=3,
            alert_count=1,
            fraud_count=0,
            ej_uploads=2,
            log_uploads=1,
        ),
        LoginAck(session_id="abc", next_seq=1, server_time=123),
        LogBegin(
            upload_id="u1",
            log_name="app.log",
            total_chunks=1,
            total_bytes=3,
            content_sha256="ab" * 32,
            severity=1,
        ),
        AdminReq(req_id="a1", opcode=1, seq=1, payload=""),
        FraudReport(
            report_id="f1",
            category=4,
            severity=2,
            detail="denies",
            seq=1,
            related_pan_last4="1111",
        ),
    ]
    for msg in samples:
        frame = encode_message(msg)
        got = FrameCodec().feed(frame)[0]
        assert type(got) is type(msg)


def test_decode_message_slice() -> None:
    msg = Heartbeat(seq=42, uptime_sec=1, cpu_load_pct=2)
    frame = encode_message(msg)
    restored = decode_message(frame[4:])
    assert isinstance(restored, Heartbeat)
    assert restored.seq == 42
