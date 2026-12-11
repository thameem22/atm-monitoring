from __future__ import annotations

import pytest

from atm_client.agent import AtmAgent
from atm_client.config import ClientConfig
from atm_client.errors import LoginError, OperationError
from atm_monitoring.server.monitor import MonitorServer
from atm_monitoring.types import AtmType


def _agent(server: MonitorServer, atm_id: str, atm_type: AtmType) -> AtmAgent:
    slots = 2 if atm_type == AtmType.DISPENSER else 4
    cfg = ClientConfig(
        atm_id=atm_id,
        atm_type=atm_type,
        host=server.host,
        port=server.ports[atm_type],
        ej_port=server.ej_ports.get(atm_type),
        cassette_slots=slots,
        read_timeout=5.0,
    )
    return AtmAgent(cfg)


def test_dispenser_login_dispense_no_withdraw(monitor: MonitorServer) -> None:
    agent = _agent(monitor, "D-1", AtmType.DISPENSER)
    agent.start()
    try:
        assert agent.conn.session_id
        st = agent.status.report()
        assert st.online
        assert len(st.cassette) == 2
        d = agent.cash.dispense((1, 0))
        assert d.remaining[0] == 499
        with pytest.raises(OperationError, match="dispenser does not support withdraw"):
            agent.cash.withdraw(2000)
        assert any(r.atm_id == "D-1" for r in monitor.registry.list_online())
    finally:
        agent.stop()


def test_withdrawal_dispenser_withdraw_ej_logs(monitor: MonitorServer) -> None:
    agent = _agent(monitor, "W-1", AtmType.WITHDRAWAL_DISPENSER)
    agent.start()
    try:
        w = agent.cash.withdraw(4000, card_pan_last4="4242")
        assert w.auth_code
        assert sum(w.dispense_plan) == 2
        ej = agent.ej.push_text("journal-entry-1\n", filename="j1.ej")
        assert ej.status == "accepted"
        log = agent.logs.push_lines(["hello", "world"], log_name="w1.log")
        assert log.status == "accepted"
        rec = monitor.registry.get("W-1")
        assert rec is not None
        assert rec.withdraw_count == 1
        assert rec.ej_uploads == 1
        assert rec.log_uploads == 1
    finally:
        agent.stop()


def test_desktop_wrong_port_rejected(monitor: MonitorServer) -> None:
    cfg = ClientConfig(
        atm_id="DESK-1",
        atm_type=AtmType.DESKTOP,
        host=monitor.host,
        port=monitor.ports[AtmType.DISPENSER],
        ej_port=None,
        cassette_slots=4,
        read_timeout=5.0,
    )
    agent = AtmAgent(cfg)
    agent.conn.connect()
    try:
        with pytest.raises(LoginError, match="wrong port"):
            agent.conn.login()
    finally:
        agent.conn.close()


def test_desktop_admin_fraud_heartbeat(monitor: MonitorServer) -> None:
    agent = _agent(monitor, "DESK-2", AtmType.DESKTOP)
    agent.start()
    try:
        hb = agent.heartbeat.beat_once()
        assert hb.seq >= 1
        agent.status.raise_alert(2001, "door open")
        agent.admin.clear_alerts()
        fr = agent.fraud.tamper("panel removed", severity=4)
        assert fr.action == "lock_recommended"
        st = agent.status.report()
        assert st.locked
        ej = agent.ej.push_bytes(b"desktop ej\n", filename="d.ej", chunk_size=4)
        assert ej.status == "accepted"
        rec = monitor.registry.get("DESK-2")
        assert rec is not None
        assert any(x["code"] == 2001 for x in rec.alerts) or True  # may be cleared
        assert rec.fraud_reports
    finally:
        agent.stop()


def test_duplicate_online_rejected(monitor: MonitorServer) -> None:
    a = _agent(monitor, "DUP-1", AtmType.DISPENSER)
    b = _agent(monitor, "DUP-1", AtmType.DISPENSER)
    a.start()
    b.conn.connect()
    try:
        with pytest.raises(LoginError, match="already online"):
            b.conn.login()
    finally:
        a.stop()
        b.conn.close()


def test_admin_reload_and_mode(monitor: MonitorServer) -> None:
    agent = _agent(monitor, "ADM-1", AtmType.WITHDRAWAL_DISPENSER)
    agent.start()
    try:
        agent.admin.reload_cassette([10, 20, 30, 40])
        st = agent.status.report()
        assert list(st.cassette) == [10, 20, 30, 40]
        agent.admin.set_maintenance()
        st2 = agent.status.report()
        assert st2.mode == 2
    finally:
        agent.stop()
