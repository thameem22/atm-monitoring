from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field

from atm_monitoring.protocol.constants import (
    FRAUD_CARD_SKIM,
    FRAUD_CASH_TRAP,
    FRAUD_CATEGORY_NAMES,
    FRAUD_GEOFENCE,
    FRAUD_MULTIPLE_DENIED,
    FRAUD_PIN_CAPTURE,
    FRAUD_SUSPICIOUS_PATTERN,
    FRAUD_TAMPER,
)
from atm_monitoring.protocol.messages import FraudAck, FraudNak, FraudReport
from atm_client.errors import OperationError
from atm_client.ops.base import OpsBase

logger = logging.getLogger(__name__)


@dataclass
class FraudHistory:
    reports: list[dict] = field(default_factory=list)

    def add(self, report_id: str, category: int, case_id: str, action: str) -> None:
        self.reports.append(
            {
                "report_id": report_id,
                "category": category,
                "category_name": FRAUD_CATEGORY_NAMES.get(category, str(category)),
                "case_id": case_id,
                "action": action,
            }
        )
        if len(self.reports) > 100:
            self.reports = self.reports[-100:]


class FraudOps(OpsBase):
    """Report fraudulent / suspicious activity to the monitoring server."""

    def __init__(self, conn) -> None:
        super().__init__(conn)
        self.history = FraudHistory()

    def report(
        self,
        category: int,
        detail: str,
        *,
        severity: int = 2,
        pan_last4: str = "",
        evidence_ref: str = "",
    ) -> FraudAck:
        if category not in FRAUD_CATEGORY_NAMES:
            raise OperationError("fraud", f"unknown category {category}", 422)
        seq = self.conn.next_seq()
        report_id = uuid.uuid4().hex[:12]
        resp = self.conn.request(
            FraudReport(
                report_id=report_id,
                category=category,
                severity=severity,
                detail=detail[:200],
                seq=seq,
                related_pan_last4=pan_last4[:4],
                evidence_ref=evidence_ref[:64],
            ),
            expect=(FraudAck, FraudNak),
        )
        if isinstance(resp, FraudNak):
            raise OperationError("fraud", resp.reason, resp.reason_code)
        assert isinstance(resp, FraudAck)
        self.history.add(report_id, category, resp.case_id, resp.action)
        logger.warning(
            "%s fraud category=%s sev=%s case=%s action=%s",
            self.atm_id,
            FRAUD_CATEGORY_NAMES[category],
            severity,
            resp.case_id,
            resp.action,
        )
        return resp

    def card_skim(self, detail: str, *, pan_last4: str = "", severity: int = 3) -> FraudAck:
        return self.report(
            FRAUD_CARD_SKIM, detail, severity=severity, pan_last4=pan_last4
        )

    def pin_capture(self, detail: str, *, pan_last4: str = "", severity: int = 3) -> FraudAck:
        return self.report(
            FRAUD_PIN_CAPTURE, detail, severity=severity, pan_last4=pan_last4
        )

    def cash_trap(self, detail: str, *, severity: int = 3) -> FraudAck:
        return self.report(FRAUD_CASH_TRAP, detail, severity=severity)

    def multiple_denied(self, detail: str, *, pan_last4: str = "", severity: int = 2) -> FraudAck:
        return self.report(
            FRAUD_MULTIPLE_DENIED, detail, severity=severity, pan_last4=pan_last4
        )

    def geofence(self, detail: str, *, severity: int = 2) -> FraudAck:
        return self.report(FRAUD_GEOFENCE, detail, severity=severity)

    def tamper(self, detail: str, *, severity: int = 4) -> FraudAck:
        return self.report(FRAUD_TAMPER, detail, severity=severity)

    def suspicious_pattern(self, detail: str, *, severity: int = 1) -> FraudAck:
        return self.report(FRAUD_SUSPICIOUS_PATTERN, detail, severity=severity)

    def snapshot(self) -> dict:
        return {"reports": list(self.history.reports), "count": len(self.history.reports)}
