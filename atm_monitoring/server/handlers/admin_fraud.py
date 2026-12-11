from __future__ import annotations

from atm_monitoring.protocol.constants import (
    ADMIN_CLEAR_ALERTS,
    ADMIN_FORCE_STATUS,
    ADMIN_LOCK,
    ADMIN_OPCODE_NAMES,
    ADMIN_REBOOT_SOFT,
    ADMIN_RELOAD_CASSETTE,
    ADMIN_SET_MODE,
    ADMIN_UNLOCK,
    FRAUD_CATEGORY_NAMES,
    MODE_NAMES,
)
from atm_monitoring.protocol.messages import (
    AdminAck,
    AdminNak,
    AdminReq,
    FraudAck,
    FraudNak,
    FraudReport,
    Message,
)
from atm_monitoring.state.registry import MonitorRegistry


def handle_admin(registry: MonitorRegistry, atm_id: str, msg: AdminReq) -> Message:
    record = registry.get(atm_id)
    if not record:
        return AdminNak(
            req_id=msg.req_id,
            opcode=msg.opcode,
            seq=msg.seq,
            reason_code=404,
            reason="unknown atm",
        )
    if msg.opcode not in ADMIN_OPCODE_NAMES:
        return AdminNak(
            req_id=msg.req_id,
            opcode=msg.opcode,
            seq=msg.seq,
            reason_code=422,
            reason="unknown admin opcode",
        )

    result = "ok"
    if msg.opcode == ADMIN_LOCK:
        registry.set_locked(atm_id, True)
        result = "locked"
    elif msg.opcode == ADMIN_UNLOCK:
        registry.set_locked(atm_id, False)
        result = "unlocked"
    elif msg.opcode == ADMIN_RELOAD_CASSETTE:
        # payload: comma-separated counts, or default fill
        slots = len(record.cassette)
        if msg.payload.strip():
            parts = [int(x) for x in msg.payload.split(",")]
            if len(parts) != slots:
                return AdminNak(
                    req_id=msg.req_id,
                    opcode=msg.opcode,
                    seq=msg.seq,
                    reason_code=422,
                    reason="cassette payload slot mismatch",
                )
            registry.update_cassette(atm_id, tuple(parts))
        else:
            registry.update_cassette(atm_id, tuple(500 for _ in range(slots)))
        result = "cassette_reloaded"
    elif msg.opcode == ADMIN_SET_MODE:
        try:
            mode = int(msg.payload.strip() or "0")
        except ValueError:
            return AdminNak(
                req_id=msg.req_id,
                opcode=msg.opcode,
                seq=msg.seq,
                reason_code=422,
                reason="mode must be int",
            )
        if mode not in MODE_NAMES:
            return AdminNak(
                req_id=msg.req_id,
                opcode=msg.opcode,
                seq=msg.seq,
                reason_code=422,
                reason="unknown mode",
            )
        registry.set_mode(atm_id, mode)
        result = f"mode={MODE_NAMES[mode]}"
    elif msg.opcode == ADMIN_CLEAR_ALERTS:
        cleared = registry.clear_alerts(atm_id)
        result = f"cleared={cleared}"
    elif msg.opcode == ADMIN_FORCE_STATUS:
        result = "status_queued"
    elif msg.opcode == ADMIN_REBOOT_SOFT:
        result = "reboot_acknowledged"

    registry.note_admin(atm_id, msg.opcode, msg.payload, result)
    registry.touch_heartbeat(atm_id, msg.seq)
    return AdminAck(req_id=msg.req_id, opcode=msg.opcode, seq=msg.seq, result=result)


def handle_fraud(registry: MonitorRegistry, atm_id: str, msg: FraudReport) -> Message:
    if msg.category not in FRAUD_CATEGORY_NAMES:
        return FraudNak(
            report_id=msg.report_id,
            seq=msg.seq,
            reason_code=422,
            reason="unknown fraud category",
        )
    if not msg.detail.strip():
        return FraudNak(
            report_id=msg.report_id,
            seq=msg.seq,
            reason_code=422,
            reason="detail required",
        )
    if msg.severity < 0 or msg.severity > 5:
        return FraudNak(
            report_id=msg.report_id,
            seq=msg.seq,
            reason_code=422,
            reason="severity out of range",
        )
    try:
        entry = registry.record_fraud(
            atm_id,
            report_id=msg.report_id,
            category=msg.category,
            severity=msg.severity,
            detail=msg.detail,
            pan_last4=msg.related_pan_last4,
            evidence_ref=msg.evidence_ref,
            seq=msg.seq,
        )
    except KeyError:
        return FraudNak(
            report_id=msg.report_id, seq=msg.seq, reason_code=404, reason="unknown atm"
        )
    registry.touch_heartbeat(atm_id, msg.seq)
    return FraudAck(
        report_id=msg.report_id,
        seq=msg.seq,
        case_id=entry["case_id"],
        action=entry["action"],
    )
