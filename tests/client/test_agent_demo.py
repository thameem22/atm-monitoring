from __future__ import annotations

from atm_client.agent import AtmAgent
from atm_client.config import ClientConfig
from atm_client.runner.scenarios import run_scenario
from atm_monitoring.server.monitor import MonitorServer
from atm_monitoring.types import AtmType


def test_run_demo_and_scenario(monitor: MonitorServer) -> None:
    cfg = ClientConfig(
        atm_id="DEMO-1",
        atm_type=AtmType.WITHDRAWAL_DISPENSER,
        host=monitor.host,
        port=monitor.ports[AtmType.WITHDRAWAL_DISPENSER],
        ej_port=monitor.ej_ports[AtmType.WITHDRAWAL_DISPENSER],
        cassette_slots=4,
        read_timeout=5.0,
    )
    agent = AtmAgent(cfg)
    agent.start()
    try:
        demo = agent.run_demo()
        assert demo["atm_id"] == "DEMO-1"
        assert "heartbeat" in demo
        storm = run_scenario(agent, "heartbeat_storm")
        assert storm["beats"] == 20
        logs = run_scenario(agent, "log_rotate")
        assert len(logs["logs"]) == 3
    finally:
        agent.stop()
