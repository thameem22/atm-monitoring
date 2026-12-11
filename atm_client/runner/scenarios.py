from __future__ import annotations

import logging
import time
from typing import Any

from atm_client.agent import AtmAgent
from atm_client.local.fraud_detector import LocalFraudDetector
from atm_client.local.journal import JournalBuilder
from atm_client.local.log_buffer import LogBuffer
from atm_monitoring.types import AtmType

logger = logging.getLogger(__name__)


def run_scenario(agent: AtmAgent, name: str = "default") -> dict[str, Any]:
    mapping = {
        "default": scenario_default,
        "heartbeat_storm": scenario_heartbeat_storm,
        "ej_burst": scenario_ej_burst,
        "log_rotate": scenario_log_rotate,
        "admin_cycle": scenario_admin_cycle,
        "fraud_escalation": scenario_fraud_escalation,
        "cash_flow": scenario_cash_flow,
    }
    fn = mapping.get(name, scenario_default)
    logger.info("%s running scenario=%s", agent.config.atm_id, name)
    return fn(agent)


def scenario_default(agent: AtmAgent) -> dict[str, Any]:
    return agent.run_demo()


def scenario_heartbeat_storm(agent: AtmAgent, count: int = 20) -> dict[str, Any]:
    rtts = []
    for _ in range(count):
        ack = agent.heartbeat.beat_once()
        rtts.append(agent.heartbeat.stats.last_rtt_ms)
        _ = ack
    return {"beats": count, "avg_rtt_ms": sum(rtts) / len(rtts) if rtts else 0.0}


def scenario_ej_burst(agent: AtmAgent, files: int = 3) -> dict[str, Any]:
    if agent.config.ej_endpoint is None:
        return {"skipped": True, "reason": "no EJ channel"}
    journal = JournalBuilder(agent.config.atm_id)
    uploaded = []
    for i in range(files):
        journal.add("marker", index=i, note=f"burst-{i}")
        ack = agent.ej.push_bytes(journal.render(), filename=f"burst-{i}.ej")
        uploaded.append(ack.upload_id)
    return {"uploaded": uploaded}


def scenario_log_rotate(agent: AtmAgent, batches: int = 3) -> dict[str, Any]:
    buf = LogBuffer(agent.config.atm_id)
    names = []
    for i in range(batches):
        for j in range(10):
            buf.info(f"batch={i} line={j}")
        name = f"{agent.config.atm_id}-batch-{i}.log"
        agent.logs.push_bytes(buf.render(drain=True), log_name=name, severity=0)
        names.append(name)
    return {"logs": names}


def scenario_admin_cycle(agent: AtmAgent) -> dict[str, Any]:
    results = []
    results.append(agent.admin.set_maintenance().result)
    results.append(agent.admin.reload_cassette().result)
    results.append(agent.admin.clear_alerts().result)
    results.append(agent.admin.set_normal().result)
    results.append(agent.admin.unlock().result)
    return {"admin_results": results}


def scenario_fraud_escalation(agent: AtmAgent) -> dict[str, Any]:
    detector = LocalFraudDetector(deny_threshold=3)
    notes = []
    for _ in range(3):
        hint = detector.note_denied("9999")
        if hint:
            notes.append(hint)
    ack = agent.fraud.multiple_denied(notes[-1] if notes else "denies", pan_last4="9999")
    # High severity should recommend lock
    severe = agent.fraud.tamper("cabinet opened without auth", severity=4)
    st = agent.status.report()
    return {
        "case_denied": ack.case_id,
        "case_tamper": severe.case_id,
        "action_tamper": severe.action,
        "locked": st.locked,
    }


def scenario_cash_flow(agent: AtmAgent) -> dict[str, Any]:
    out: dict[str, Any] = {}
    journal = JournalBuilder(agent.config.atm_id)
    if agent.config.atm_type != AtmType.DISPENSER:
        try:
            w = agent.cash.withdraw(6000, card_pan_last4="4242")
            journal.withdraw("w1", 6000, "4242")
            out["withdraw"] = {"auth": w.auth_code, "plan": list(w.dispense_plan)}
        except Exception as exc:
            out["withdraw_error"] = str(exc)
    try:
        amounts = tuple([1] + [0] * (agent.config.cassette_slots - 1))
        d = agent.cash.dispense(amounts)
        journal.dispense("d1", list(amounts))
        out["dispense"] = {"remaining": list(d.remaining)}
    except Exception as exc:
        out["dispense_error"] = str(exc)
    if agent.config.ej_endpoint is not None:
        agent.ej.push_bytes(journal.render(), filename="cash-flow.ej")
        out["ej"] = True
    time.sleep(0.05)
    return out
