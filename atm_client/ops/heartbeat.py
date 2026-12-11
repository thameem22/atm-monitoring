from __future__ import annotations

import logging
import random
import threading
import time
from dataclasses import dataclass, field

from atm_monitoring.protocol.messages import Heartbeat, HeartbeatAck
from atm_client.ops.base import OpsBase

logger = logging.getLogger(__name__)


@dataclass
class HeartbeatStats:
    sent: int = 0
    acked: int = 0
    failures: int = 0
    last_rtt_ms: float = 0.0
    last_server_time: int = 0
    rtts_ms: list[float] = field(default_factory=list)

    def record_ok(self, rtt_ms: float, server_time: int) -> None:
        self.sent += 1
        self.acked += 1
        self.last_rtt_ms = rtt_ms
        self.last_server_time = server_time
        self.rtts_ms.append(rtt_ms)
        if len(self.rtts_ms) > 200:
            self.rtts_ms = self.rtts_ms[-200:]

    def record_fail(self) -> None:
        self.sent += 1
        self.failures += 1

    @property
    def avg_rtt_ms(self) -> float:
        if not self.rtts_ms:
            return 0.0
        return sum(self.rtts_ms) / len(self.rtts_ms)


class HeartbeatOps(OpsBase):
    """Periodic and on-demand heartbeats over the primary sync TCP socket."""

    def __init__(self, conn) -> None:
        super().__init__(conn)
        self.stats = HeartbeatStats()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._cpu_bias = random.randint(5, 25)

    def beat_once(self, *, cpu_load_pct: int | None = None) -> HeartbeatAck:
        seq = self.conn.next_seq()
        cpu = self._cpu_bias if cpu_load_pct is None else max(0, min(100, cpu_load_pct))
        # Simulate mild load jitter without needing psutil.
        cpu = max(0, min(100, cpu + random.randint(-3, 3)))
        msg = Heartbeat(seq=seq, uptime_sec=self.conn.uptime_sec, cpu_load_pct=cpu)
        t0 = time.perf_counter()
        try:
            resp = self.conn.request(msg, expect=(HeartbeatAck,))
        except Exception:
            self.stats.record_fail()
            raise
        rtt_ms = (time.perf_counter() - t0) * 1000.0
        assert isinstance(resp, HeartbeatAck)
        self.stats.record_ok(rtt_ms, resp.server_time)
        logger.debug(
            "%s heartbeat seq=%s rtt=%.1fms server_time=%s",
            self.atm_id,
            seq,
            rtt_ms,
            resp.server_time,
        )
        return resp

    def start_background(self, interval: float | None = None) -> None:
        if self._thread and self._thread.is_alive():
            return
        period = interval if interval is not None else self.conn.config.heartbeat_interval
        self._stop.clear()

        def _loop() -> None:
            while not self._stop.wait(period):
                try:
                    self.beat_once()
                except Exception as exc:
                    logger.warning("%s heartbeat loop error: %s", self.atm_id, exc)

        self._thread = threading.Thread(
            target=_loop, name=f"hb-{self.atm_id}", daemon=True
        )
        self._thread.start()
        logger.info("%s heartbeat thread started interval=%s", self.atm_id, period)

    def stop_background(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None

    def snapshot(self) -> dict:
        return {
            "sent": self.stats.sent,
            "acked": self.stats.acked,
            "failures": self.stats.failures,
            "last_rtt_ms": self.stats.last_rtt_ms,
            "avg_rtt_ms": self.stats.avg_rtt_ms,
            "last_server_time": self.stats.last_server_time,
        }
