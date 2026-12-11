from __future__ import annotations

import logging
import uuid

from atm_monitoring.protocol.messages import (
    DispenseAck,
    DispenseNak,
    DispenseReq,
    WithdrawAck,
    WithdrawNak,
    WithdrawReq,
)
from atm_monitoring.types import AtmType
from atm_client.errors import OperationError
from atm_client.ops.base import OpsBase

logger = logging.getLogger(__name__)


class CashOps(OpsBase):
    def __init__(self, conn) -> None:
        super().__init__(conn)
        self.dispense_ok = 0
        self.withdraw_ok = 0

    def dispense(self, amounts: tuple[int, ...] | list[int], *, req_id: str | None = None) -> DispenseAck:
        seq = self.conn.next_seq()
        rid = req_id or uuid.uuid4().hex[:12]
        resp = self.conn.request(
            DispenseReq(req_id=rid, amounts=tuple(int(x) for x in amounts), seq=seq),
            expect=(DispenseAck, DispenseNak),
        )
        if isinstance(resp, DispenseNak):
            raise OperationError("dispense", resp.reason, resp.reason_code)
        assert isinstance(resp, DispenseAck)
        self.dispense_ok += 1
        logger.info("%s dispense remaining=%s", self.atm_id, list(resp.remaining))
        return resp

    def withdraw(
        self,
        amount_cents: int,
        *,
        card_pan_last4: str = "1234",
        req_id: str | None = None,
    ) -> WithdrawAck:
        if self.atm_type == AtmType.DISPENSER:
            raise OperationError("withdraw", "dispenser does not support withdraw", 403)
        seq = self.conn.next_seq()
        rid = req_id or uuid.uuid4().hex[:12]
        resp = self.conn.request(
            WithdrawReq(
                req_id=rid,
                card_pan_last4=card_pan_last4[:4],
                amount_cents=int(amount_cents),
                seq=seq,
            ),
            expect=(WithdrawAck, WithdrawNak),
        )
        if isinstance(resp, WithdrawNak):
            raise OperationError("withdraw", resp.reason, resp.reason_code)
        assert isinstance(resp, WithdrawAck)
        self.withdraw_ok += 1
        logger.info(
            "%s withdraw auth=%s plan=%s",
            self.atm_id,
            resp.auth_code,
            list(resp.dispense_plan),
        )
        return resp

    def snapshot(self) -> dict:
        return {"dispense_ok": self.dispense_ok, "withdraw_ok": self.withdraw_ok}
