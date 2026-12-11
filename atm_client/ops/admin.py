from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field

from atm_monitoring.protocol.constants import (
    ADMIN_CLEAR_ALERTS,
    ADMIN_FORCE_STATUS,
    ADMIN_LOCK,
    ADMIN_OPCODE_NAMES,
    ADMIN_REBOOT_SOFT,
    ADMIN_RELOAD_CASSETTE,
    ADMIN_SET_MODE,
    ADMIN_UNLOCK,
    MODE_MAINTENANCE,
    MODE_NORMAL,
    MODE_OUT_OF_SERVICE,
)
from atm_monitoring.protocol.messages import AdminAck, AdminNak, AdminReq
from atm_client.errors import OperationError
from atm_client.ops.base import OpsBase

logger = logging.getLogger(__name__)


@dataclass
class AdminHistory:
    entries: list[dict] = field(default_factory=list)

    def add(self, opcode: int, result: str, payload: str) -> None:
        self.entries.append(
            {
                "opcode": opcode,
                "name": ADMIN_OPCODE_NAMES.get(opcode, str(opcode)),
                "result": result,
                "payload": payload,
            }
        )
        if len(self.entries) > 100:
            self.entries = self.entries[-100:]


class AdminOps(OpsBase):
    """Admin operations reported to / executed via the monitoring server."""

    def __init__(self, conn) -> None:
        super().__init__(conn)
        self.history = AdminHistory()

    def _exec(self, opcode: int, payload: str = "") -> AdminAck:
        seq = self.conn.next_seq()
        req_id = uuid.uuid4().hex[:12]
        resp = self.conn.request(
            AdminReq(req_id=req_id, opcode=opcode, seq=seq, payload=payload[:200]),
            expect=(AdminAck, AdminNak),
        )
        if isinstance(resp, AdminNak):
            raise OperationError(
                ADMIN_OPCODE_NAMES.get(opcode, "admin"),
                resp.reason,
                resp.reason_code,
            )
        assert isinstance(resp, AdminAck)
        self.history.add(opcode, resp.result, payload)
        logger.info(
            "%s admin %s -> %s",
            self.atm_id,
            ADMIN_OPCODE_NAMES.get(opcode, opcode),
            resp.result,
        )
        return resp

    def lock(self) -> AdminAck:
        return self._exec(ADMIN_LOCK)

    def unlock(self) -> AdminAck:
        return self._exec(ADMIN_UNLOCK)

    def reload_cassette(self, counts: list[int] | None = None) -> AdminAck:
        payload = "" if counts is None else ",".join(str(int(x)) for x in counts)
        return self._exec(ADMIN_RELOAD_CASSETTE, payload)

    def set_mode(self, mode: int) -> AdminAck:
        return self._exec(ADMIN_SET_MODE, str(int(mode)))

    def set_normal(self) -> AdminAck:
        return self.set_mode(MODE_NORMAL)

    def set_out_of_service(self) -> AdminAck:
        return self.set_mode(MODE_OUT_OF_SERVICE)

    def set_maintenance(self) -> AdminAck:
        return self.set_mode(MODE_MAINTENANCE)

    def clear_alerts(self) -> AdminAck:
        return self._exec(ADMIN_CLEAR_ALERTS)

    def force_status(self) -> AdminAck:
        return self._exec(ADMIN_FORCE_STATUS)

    def reboot_soft(self) -> AdminAck:
        return self._exec(ADMIN_REBOOT_SOFT)

    def snapshot(self) -> dict:
        return {"history": list(self.history.entries), "count": len(self.history.entries)}
