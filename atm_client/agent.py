from __future__ import annotations

import json
import logging
from typing import Any

from atm_client.config import ClientConfig
from atm_client.connection import SyncConnection
from atm_client.ops.admin import AdminOps
from atm_client.ops.cash import CashOps
from atm_client.ops.ej import EjOps
from atm_client.ops.fraud import FraudOps
from atm_client.ops.heartbeat import HeartbeatOps
from atm_client.ops.logs import LogOps
from atm_client.ops.status import StatusOps

logger = logging.getLogger(__name__)


class AtmAgent:
    """High-level sync ATM client composing all operational surfaces.

    Designed so an Alignerr/Taiga agent can spawn many processes:

        agent = AtmAgent(ClientConfig(atm_id="DSP-01", atm_type="dispenser"))
        agent.start()
        agent.run_demo()
        agent.stop()
    """

    def __init__(self, config: ClientConfig) -> None:
        self.config = config
        self.conn = SyncConnection(config)
        self.heartbeat = HeartbeatOps(self.conn)
        self.status = StatusOps(self.conn)
        self.ej = EjOps(self.conn)
        self.logs = LogOps(self.conn)
        self.admin = AdminOps(self.conn)
        self.fraud = FraudOps(self.conn)
        self.cash = CashOps(self.conn)
        self._started = False

    def start(self, *, background: bool = False) -> None:
        self.conn.connect()
        self.conn.login()
        if background:
            self.heartbeat.start_background()
            self.status.start_background()
        self._started = True
        logger.info("agent started %s", json.dumps(self.config.to_dict()))

    def stop(self) -> None:
        self.heartbeat.stop_background()
        self.status.stop_background()
        try:
            if self.conn.logged_in:
                self.conn.logout()
        finally:
            self.conn.close()
        self._started = False

    def __enter__(self) -> AtmAgent:
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()

    def run_demo(self) -> dict[str, Any]:
        """Exercise the major ops for this ATM type."""
        out: dict[str, Any] = {"atm_id": self.config.atm_id}
        out["heartbeat"] = {"seq": self.heartbeat.beat_once().seq}
        st = self.status.report()
        out["status"] = {
            "online": st.online,
            "cassette": list(st.cassette),
            "locked": st.locked,
        }
        try:
            amounts = tuple([1] + [0] * (self.config.cassette_slots - 1))
            d = self.cash.dispense(amounts)
            out["dispense"] = {"remaining": list(d.remaining)}
        except Exception as exc:
            out["dispense_error"] = str(exc)
        try:
            w = self.cash.withdraw(4000)
            out["withdraw"] = {"auth": w.auth_code, "plan": list(w.dispense_plan)}
        except Exception as exc:
            out["withdraw_error"] = str(exc)
        self.status.raise_alert(1001, "demo alert")
        out["logs"] = {"status": self.logs.push_runtime_snapshot().status}
        if self.config.ej_endpoint is not None:
            out["ej"] = {
                "status": self.ej.push_text(
                    f"EJ demo for {self.config.atm_id}\n", filename="demo-ej.txt"
                ).status
            }
        try:
            out["admin"] = {"result": self.admin.clear_alerts().result}
        except Exception as exc:
            out["admin_error"] = str(exc)
        try:
            fr = self.fraud.suspicious_pattern("demo pattern", severity=1)
            out["fraud"] = {"case_id": fr.case_id, "action": fr.action}
        except Exception as exc:
            out["fraud_error"] = str(exc)
        out["snapshot"] = self.snapshot()
        return out

    def snapshot(self) -> dict[str, Any]:
        return {
            "config": self.config.to_dict(),
            "session_id": self.conn.session_id,
            "seq": self.conn.seq,
            "logged_in": self.conn.logged_in,
            "heartbeat": self.heartbeat.snapshot(),
            "status": self.status.snapshot(),
            "ej": self.ej.snapshot(),
            "logs": self.logs.snapshot(),
            "admin": self.admin.snapshot(),
            "fraud": self.fraud.snapshot(),
            "cash": self.cash.snapshot(),
        }
