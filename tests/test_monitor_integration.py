from __future__ import annotations

import pytest

from atm_monitoring.client.atm_client import AtmClient
from atm_monitoring.server.monitor import MonitorServer
from atm_monitoring.types import AtmType


async def _client_for(server: MonitorServer, atm_id: str, atm_type: AtmType) -> AtmClient:
    return AtmClient(
        atm_id=atm_id,
        atm_type=atm_type,
        host=server.host,
        port=server.ports[atm_type],
        ej_port=server.ej_ports.get(atm_type),
        cassette_slots=4 if atm_type != AtmType.DISPENSER else 2,
    )


@pytest.mark.asyncio
async def test_dispenser_login_dispense_no_withdraw(monitor: MonitorServer) -> None:
    client = await _client_for(monitor, "D-1", AtmType.DISPENSER)
    await client.connect()
    try:
        ack = await client.login()
        assert ack.session_id
        st = await client.status()
        assert st.online
        assert len(st.cassette) == 2
        d = await client.dispense((1, 0))
        assert d.remaining[0] == 499
        with pytest.raises(RuntimeError, match="dispenser does not support withdraw"):
            await client.withdraw(2000)
        online = monitor.registry.list_online()
        assert any(r.atm_id == "D-1" for r in online)
    finally:
        await client.logout()
        await client.close()


@pytest.mark.asyncio
async def test_withdrawal_dispenser_withdraw_and_ej(monitor: MonitorServer) -> None:
    client = await _client_for(monitor, "W-1", AtmType.WITHDRAWAL_DISPENSER)
    await client.connect()
    try:
        await client.login()
        w = await client.withdraw(4000, card_pan_last4="4242")
        assert w.auth_code
        assert sum(w.dispense_plan) == 2  # $20 notes for $40
        ej = await client.upload_ej(b"journal-entry-1\n")
        assert ej.status == "accepted"
        rec = monitor.registry.get("W-1")
        assert rec is not None
        assert rec.withdraw_count == 1
        assert rec.ej_uploads == 1
    finally:
        await client.logout()
        await client.close()


@pytest.mark.asyncio
async def test_desktop_wrong_port_rejected(monitor: MonitorServer) -> None:
    # Connect desktop ATM to dispenser port
    client = AtmClient(
        atm_id="DESK-1",
        atm_type=AtmType.DESKTOP,
        host=monitor.host,
        port=monitor.ports[AtmType.DISPENSER],
        ej_port=None,
        cassette_slots=4,
    )
    await client.connect()
    try:
        with pytest.raises(RuntimeError, match="wrong port"):
            await client.login()
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_desktop_alert_and_heartbeat(monitor: MonitorServer) -> None:
    client = await _client_for(monitor, "DESK-2", AtmType.DESKTOP)
    await client.connect()
    try:
        await client.login()
        hb = await client.heartbeat()
        assert hb.seq >= 1
        await client.alert(2001, "door open")
        rec = monitor.registry.get("DESK-2")
        assert rec is not None
        assert any(x["code"] == 2001 for x in rec.alerts)
        ej = await client.upload_ej(b"desktop ej\n", chunk_size=4)
        assert ej.status == "accepted"
    finally:
        await client.logout()
        await client.close()


@pytest.mark.asyncio
async def test_duplicate_online_rejected(monitor: MonitorServer) -> None:
    a = await _client_for(monitor, "DUP-1", AtmType.DISPENSER)
    b = await _client_for(monitor, "DUP-1", AtmType.DISPENSER)
    await a.connect()
    await a.login()
    await b.connect()
    try:
        with pytest.raises(RuntimeError, match="already online"):
            await b.login()
    finally:
        await a.logout()
        await a.close()
        await b.close()
