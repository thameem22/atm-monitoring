"""Spin up the sync monitor and three typed ATM clients briefly."""

from __future__ import annotations

import json
import threading
import time

from atm_client.agent import AtmAgent
from atm_client.config import ClientConfig
from atm_monitoring.server.monitor import MonitorServer
from atm_monitoring.types import AtmType


def main() -> None:
    server = MonitorServer(host="127.0.0.1")
    server.start()
    print(json.dumps(server.endpoints(), indent=2))

    configs = [
        ClientConfig(atm_id="DSP-01", atm_type=AtmType.DISPENSER, cassette_slots=2),
        ClientConfig(atm_id="WD-01", atm_type=AtmType.WITHDRAWAL_DISPENSER),
        ClientConfig(atm_id="DT-01", atm_type=AtmType.DESKTOP),
    ]
    agents = [AtmAgent(c) for c in configs]
    try:
        for a in agents:
            a.start()
            print(json.dumps({"login": a.snapshot()["config"] | {"session_id": a.conn.session_id}}))
        agents[0].cash.dispense((2, 0))
        agents[1].cash.withdraw(6000)
        agents[1].ej.push_text("wd journal\n")
        agents[1].logs.push_runtime_snapshot()
        agents[2].status.raise_alert(9, "paper low")
        agents[2].fraud.suspicious_pattern("odd timing")
        agents[2].ej.push_text("desktop journal\n")
        agents[2].admin.clear_alerts()
        # background heartbeats briefly
        agents[0].heartbeat.start_background(interval=0.2)
        time.sleep(0.5)
        agents[0].heartbeat.stop_background()
        print(json.dumps({"monitor": server.registry.snapshot_all()}, indent=2))
    finally:
        for a in agents:
            a.stop()
        server.stop()


if __name__ == "__main__":
    main()
