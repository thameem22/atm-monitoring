from __future__ import annotations

from atm_monitoring.protocol.codec import FrameCodec, decode_message, encode_message
from atm_monitoring.protocol.messages import (
    Alert,
    DispenseReq,
    Heartbeat,
    Login,
    LoginAck,
    StatusRsp,
    WithdrawReq,
)


def test_roundtrip_login() -> None:
    msg = Login(atm_id="ATM001", atm_type=1, resume_seq=7, cassette_slots=4)
    frame = encode_message(msg)
    codec = FrameCodec()
    out = codec.feed(frame)
    assert len(out) == 1
    got = out[0]
    assert isinstance(got, Login)
    assert got.atm_id == "ATM001"
    assert got.atm_type == 1
    assert got.resume_seq == 7
    assert got.cassette_slots == 4


def test_fragmented_frames() -> None:
    a = encode_message(Heartbeat(seq=1))
    b = encode_message(Heartbeat(seq=2))
    blob = a + b
    codec = FrameCodec()
    mid = len(blob) // 2
    first = codec.feed(blob[:mid])
    second = codec.feed(blob[mid:])
    msgs = first + second
    assert [m.seq for m in msgs] == [1, 2]  # type: ignore[attr-defined]


def test_dispense_and_withdraw_roundtrip() -> None:
    d = DispenseReq(req_id="r1", amounts=(1, 2, 0, 0), seq=9)
    w = WithdrawReq(req_id="r2", card_pan_last4="9999", amount_cents=2000, seq=10)
    for msg in (d, w):
        restored = decode_message(encode_message(msg)[4:])
        assert type(restored) is type(msg)


def test_alert_and_status() -> None:
    alert = Alert(atm_id="A", code=7, message="jam", seq=3)
    status = StatusRsp(atm_id="A", atm_type=2, cassette=(10, 20), online=True, seq=3)
    ack = LoginAck(session_id="abc", next_seq=1, server_time=123)
    for msg in (alert, status, ack):
        frame = encode_message(msg)
        got = FrameCodec().feed(frame)[0]
        assert type(got) is type(msg)
