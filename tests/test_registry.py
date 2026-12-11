from __future__ import annotations

from atm_monitoring.state.registry import MonitorRegistry
from atm_monitoring.types import AtmType


def test_register_and_snapshot() -> None:
    reg = MonitorRegistry()
    rec = reg.register(
        atm_id="A1",
        atm_type=AtmType.DISPENSER,
        session_id="s1",
        cassette=(100, 100),
        resume_seq=0,
        peer="127.0.0.1:1",
    )
    assert rec.online
    assert len(reg.list_online()) == 1
    reg.note_dispense("A1")
    reg.add_alert("A1", 1, "low", 1)
    snap = reg.snapshot_all()[0]
    assert snap["dispense_count"] == 1
    assert snap["alert_count"] == 1
    reg.unregister("A1")
    assert reg.list_online() == []
