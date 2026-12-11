from __future__ import annotations

import hashlib

from atm_monitoring.protocol.messages import (
    DispenseAck,
    DispenseNak,
    DispenseReq,
    Message,
    WithdrawAck,
    WithdrawNak,
    WithdrawReq,
)
from atm_monitoring.state.registry import MonitorRegistry
from atm_monitoring.types import AtmType


def handle_dispense(
    registry: MonitorRegistry,
    atm_id: str,
    atm_type: AtmType,
    msg: DispenseReq,
) -> Message:
    record = registry.get(atm_id)
    if not record:
        return DispenseNak(req_id=msg.req_id, seq=msg.seq, reason_code=404, reason="unknown atm")
    if record.locked:
        return DispenseNak(req_id=msg.req_id, seq=msg.seq, reason_code=423, reason="atm locked")
    if len(msg.amounts) != len(record.cassette):
        return DispenseNak(
            req_id=msg.req_id, seq=msg.seq, reason_code=422, reason="amount slots mismatch"
        )
    remaining: list[int] = []
    for have, need in zip(record.cassette, msg.amounts, strict=True):
        if need < 0 or need > have:
            return DispenseNak(
                req_id=msg.req_id, seq=msg.seq, reason_code=409, reason="insufficient notes"
            )
        remaining.append(have - need)
    new_cassette = tuple(remaining)
    registry.update_cassette(atm_id, new_cassette)
    registry.note_dispense(atm_id)
    registry.touch_heartbeat(atm_id, msg.seq)
    return DispenseAck(req_id=msg.req_id, seq=msg.seq, remaining=new_cassette)


def handle_withdraw(
    registry: MonitorRegistry,
    atm_id: str,
    atm_type: AtmType,
    msg: WithdrawReq,
) -> Message:
    if atm_type == AtmType.DISPENSER:
        return WithdrawNak(
            req_id=msg.req_id,
            seq=msg.seq,
            reason_code=403,
            reason="dispenser does not support withdraw",
        )
    record = registry.get(atm_id)
    if not record:
        return WithdrawNak(req_id=msg.req_id, seq=msg.seq, reason_code=404, reason="unknown atm")
    if record.locked:
        return WithdrawNak(req_id=msg.req_id, seq=msg.seq, reason_code=423, reason="atm locked")
    if msg.amount_cents <= 0 or msg.amount_cents % 100 != 0:
        return WithdrawNak(
            req_id=msg.req_id,
            seq=msg.seq,
            reason_code=422,
            reason="amount must be whole dollars in cents",
        )
    notes_needed = max(1, msg.amount_cents // 2000)
    plan = [0] * len(record.cassette)
    remaining_need = notes_needed
    for i, have in enumerate(record.cassette):
        take = min(have, remaining_need)
        plan[i] = take
        remaining_need -= take
        if remaining_need == 0:
            break
    if remaining_need > 0:
        return WithdrawNak(
            req_id=msg.req_id, seq=msg.seq, reason_code=409, reason="insufficient cash"
        )
    auth = hashlib.sha1(f"{atm_id}:{msg.req_id}:{msg.seq}".encode()).hexdigest()[:8]
    registry.note_withdraw(atm_id)
    registry.touch_heartbeat(atm_id, msg.seq)
    return WithdrawAck(
        req_id=msg.req_id, seq=msg.seq, auth_code=auth, dispense_plan=tuple(plan)
    )
