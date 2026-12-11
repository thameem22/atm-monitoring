from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field

from atm_monitoring.protocol.messages import Alert, AlertAck, StatusReq, StatusRsp
from atm_client.ops.base import OpsBase

logger = logging.getLogger(__name__)


@dataclass
class StatusCache:
    last: StatusRsp | None = None
    history: list[dict] = field(default_factory=list)
    alerts_sent: int = 0

    def push(self, rsp: StatusRsp) -> None:
        self.last = rsp
        self.history.append(
            {
                "ts": time.time(),
                "cassette": list(rsp.cassette),
                "online": rsp.online,
                "locked": rsp.locked,
                "mode": rsp.mode,
                "alert_count": rsp.alert_count,
                "fraud_count": rsp.fraud_count,
            }
        )
        if len(self.history) > 100:
            self.history = self.history[-100:]


class StatusOps(OpsBase):
    """Pull monitor-side status and push local alerts."""

    def __init__(self, conn) -> None:
        super().__init__(conn)
        self.cache = StatusCache()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def report(self, *, detail_level: int = 1) -> StatusRsp:
        seq = self.conn.seq
        resp = self.conn.request(
            StatusReq(seq=seq, detail_level=detail_level),
            expect=(StatusRsp,),
        )
        assert isinstance(resp, StatusRsp)
        self.cache.push(resp)
        logger.info(
            "%s status online=%s locked=%s mode=%s cassette=%s alerts=%s fraud=%s",
            self.atm_id,
            resp.online,
            resp.locked,
            resp.mode,
            list(resp.cassette),
            resp.alert_count,
            resp.fraud_count,
        )
        return resp

    def raise_alert(self, code: int, message: str) -> AlertAck:
        seq = self.conn.next_seq()
        resp = self.conn.request(
            Alert(atm_id=self.atm_id, code=code, message=message[:120], seq=seq),
            expect=(AlertAck,),
        )
        assert isinstance(resp, AlertAck)
        self.cache.alerts_sent += 1
        logger.warning("%s alert code=%s msg=%s", self.atm_id, code, message)
        return resp

    def cassette_low(self, threshold: int = 50) -> list[int]:
        """Return slot indexes under threshold; raise alert if any."""
        rsp = self.report(detail_level=1)
        low = [i for i, n in enumerate(rsp.cassette) if n < threshold]
        if low:
            self.raise_alert(1001, f"cassette low slots={low} levels={list(rsp.cassette)}")
        return low

    def start_background(self, interval: float | None = None) -> None:
        if self._thread and self._thread.is_alive():
            return
        period = interval if interval is not None else self.conn.config.status_interval
        self._stop.clear()

        def _loop() -> None:
            while not self._stop.wait(period):
                try:
                    self.report()
                except Exception as exc:
                    logger.warning("%s status loop error: %s", self.atm_id, exc)

        self._thread = threading.Thread(
            target=_loop, name=f"status-{self.atm_id}", daemon=True
        )
        self._thread.start()

    def stop_background(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None

    def snapshot(self) -> dict:
        last = self.cache.last
        return {
            "alerts_sent": self.cache.alerts_sent,
            "history_len": len(self.cache.history),
            "last": None
            if last is None
            else {
                "online": last.online,
                "locked": last.locked,
                "mode": last.mode,
                "cassette": list(last.cassette),
                "alert_count": last.alert_count,
                "fraud_count": last.fraud_count,
                "ej_uploads": last.ej_uploads,
                "log_uploads": last.log_uploads,
            },
        }
