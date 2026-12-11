from __future__ import annotations

import time

import pytest

from atm_monitoring.server.monitor import MonitorServer
from atm_monitoring.state.registry import MonitorRegistry
from atm_monitoring.types import AtmType


@pytest.fixture
def monitor() -> MonitorServer:
    registry = MonitorRegistry()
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
    server = MonitorServer(
        host="127.0.0.1",
        ports=ports,
        ej_ports=ej_ports,
        registry=registry,
        read_timeout=5.0,
    )
    server.start()
    # Brief settle for listener threads
    time.sleep(0.05)
    try:
        yield server
    finally:
        server.stop()
