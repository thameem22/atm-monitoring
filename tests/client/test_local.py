from __future__ import annotations

from atm_client.local.fraud_detector import LocalFraudDetector
from atm_client.local.journal import JournalBuilder
from atm_client.local.log_buffer import LogBuffer


def test_journal_render() -> None:
    j = JournalBuilder("ATM1")
    j.dispense("r1", [1, 0])
    j.withdraw("r2", 2000, "1234")
    blob = j.render()
    assert b"ATM1" in blob
    assert b"dispense" in blob


def test_log_buffer_drain() -> None:
    buf = LogBuffer("ATM1", capacity=10)
    for i in range(5):
        buf.info(f"line-{i}")
    assert len(buf) == 5
    lines = buf.drain()
    assert len(lines) == 5
    assert len(buf) == 0


def test_fraud_detector_denies() -> None:
    d = LocalFraudDetector(deny_threshold=3, window_sec=60)
    assert d.note_denied("1111") is None
    assert d.note_denied("1111") is None
    assert d.note_denied("1111") is not None
