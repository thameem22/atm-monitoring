from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest

from atm_monitoring.server.monitor import MonitorServer
from atm_monitoring.state.registry import MonitorRegistry
from atm_monitoring.types import AtmType


@pytest.fixture
async def monitor() -> AsyncIterator[MonitorServer]:
    # Ephemeral ports: bind 0 then read assigned ports
    registry = MonitorRegistry()
    # Start with port 0 for all — need custom bind then remap
    ports = {
        AtmType.DISPENSER: 0,
        AtmType.WITHDRAWAL_DISPENSER: 0,
        AtmType.DESKTOP: 0,
    }
    ej_ports = {
        AtmType.DISPENSER: None,
        AtmType.WITHDRAWAL_DISPENSER: 0,
        AtmType.DESKTOP: 0,
    }
    server = MonitorServer(host="127.0.0.1", ports=ports, ej_ports=ej_ports, registry=registry)

    # Patch start to capture actual ports
    primary_servers = []
    ej_servers = []

    async def start_ephemeral() -> None:
        import asyncio as aio

        from atm_monitoring.server.monitor import logger

        for atm_type, _port in ports.items():
            s = await aio.start_server(
                server._make_handler(atm_type, channel="primary"),
                server.host,
                0,
            )
            server._servers.append(s)
            bound = s.sockets[0].getsockname()[1]
            server.ports[atm_type] = bound
            primary_servers.append(s)
            logger.info("test primary %s port %s", atm_type.name, bound)
        for atm_type, _port in ej_ports.items():
            if _port is None and AtmType.DISPENSER == atm_type:
                server.ej_ports[atm_type] = None
                continue
            s = await aio.start_server(
                server._make_handler(atm_type, channel="ej"),
                server.host,
                0,
            )
            server._servers.append(s)
            bound = s.sockets[0].getsockname()[1]
            server.ej_ports[atm_type] = bound
            ej_servers.append(s)
            logger.info("test ej %s port %s", atm_type.name, bound)

    await start_ephemeral()
    serve_task = asyncio.create_task(server.serve_forever())
    try:
        yield server
    finally:
        serve_task.cancel()
        await server.stop()
