from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from threading import RLock
from typing import Any

from atm_monitoring.protocol.constants import (
    MODE_FRAUD_LOCK,
    MODE_NORMAL,
)
from atm_monitoring.types import AtmType


@dataclass
class AtmRecord:
    atm_id: str
    atm_type: AtmType
    session_id: str
    cassette: tuple[int, ...]
    seq: int = 0
    online: bool = True
    locked: bool = False
    mode: int = MODE_NORMAL
    last_heartbeat: float = field(default_factory=time.time)
    last_cpu_load: int = 0
    last_uptime: int = 0
    connected_at: float = field(default_factory=time.time)
    peer: str = ""
    alerts: list[dict[str, Any]] = field(default_factory=list)
    fraud_reports: list[dict[str, Any]] = field(default_factory=list)
    admin_ops: list[dict[str, Any]] = field(default_factory=list)
    log_files: list[dict[str, Any]] = field(default_factory=list)
    ej_files: list[dict[str, Any]] = field(default_factory=list)
    dispense_count: int = 0
    withdraw_count: int = 0
    ej_uploads: int = 0
    log_uploads: int = 0

    def snapshot(self) -> dict[str, Any]:
        return {
            "atm_id": self.atm_id,
            "atm_type": int(self.atm_type),
            "atm_type_name": self.atm_type.name.lower(),
            "session_id": self.session_id,
            "cassette": list(self.cassette),
            "seq": self.seq,
            "online": self.online,
            "locked": self.locked,
            "mode": self.mode,
            "last_heartbeat": self.last_heartbeat,
            "last_cpu_load": self.last_cpu_load,
            "last_uptime": self.last_uptime,
            "connected_at": self.connected_at,
            "peer": self.peer,
            "dispense_count": self.dispense_count,
            "withdraw_count": self.withdraw_count,
            "ej_uploads": self.ej_uploads,
            "log_uploads": self.log_uploads,
            "alert_count": len(self.alerts),
            "fraud_count": len(self.fraud_reports),
            "admin_count": len(self.admin_ops),
        }


class MonitorRegistry:
    """Thread-safe in-memory monitor state for connected ATMs."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._by_id: dict[str, AtmRecord] = {}
        self._by_session: dict[str, str] = {}
        self._events: list[dict[str, Any]] = []
        self._fraud_cases: dict[str, dict[str, Any]] = {}
        self._max_events = 8000

    def register(
        self,
        *,
        atm_id: str,
        atm_type: AtmType,
        session_id: str,
        cassette: tuple[int, ...],
        resume_seq: int,
        peer: str,
    ) -> AtmRecord:
        with self._lock:
            existing = self._by_id.get(atm_id)
            if existing and existing.online:
                raise ValueError(f"ATM already online: {atm_id}")
            record = AtmRecord(
                atm_id=atm_id,
                atm_type=atm_type,
                session_id=session_id,
                cassette=cassette,
                seq=resume_seq,
                peer=peer,
            )
            self._by_id[atm_id] = record
            self._by_session[session_id] = atm_id
            self._push_event("login", atm_id, {"session_id": session_id, "atm_type": int(atm_type)})
            return record

    def unregister(self, atm_id: str, reason: str = "logout") -> None:
        with self._lock:
            record = self._by_id.get(atm_id)
            if not record:
                return
            record.online = False
            self._by_session.pop(record.session_id, None)
            self._push_event("logout", atm_id, {"reason": reason})

    def get(self, atm_id: str) -> AtmRecord | None:
        with self._lock:
            return self._by_id.get(atm_id)

    def get_by_session(self, session_id: str) -> AtmRecord | None:
        with self._lock:
            atm_id = self._by_session.get(session_id)
            return self._by_id.get(atm_id) if atm_id else None

    def touch_heartbeat(
        self, atm_id: str, seq: int, *, uptime_sec: int = 0, cpu_load_pct: int = 0
    ) -> None:
        with self._lock:
            record = self._by_id.get(atm_id)
            if not record:
                return
            record.last_heartbeat = time.time()
            record.seq = max(record.seq, seq)
            record.last_uptime = uptime_sec
            record.last_cpu_load = cpu_load_pct

    def update_cassette(self, atm_id: str, cassette: tuple[int, ...]) -> None:
        with self._lock:
            record = self._by_id.get(atm_id)
            if record:
                record.cassette = cassette

    def note_dispense(self, atm_id: str) -> None:
        with self._lock:
            record = self._by_id.get(atm_id)
            if record:
                record.dispense_count += 1

    def note_withdraw(self, atm_id: str) -> None:
        with self._lock:
            record = self._by_id.get(atm_id)
            if record:
                record.withdraw_count += 1

    def store_ej(
        self,
        atm_id: str,
        *,
        upload_id: str,
        filename: str,
        sha256: str,
        size: int,
    ) -> None:
        with self._lock:
            record = self._by_id.get(atm_id)
            if not record:
                return
            record.ej_uploads += 1
            record.ej_files.append(
                {
                    "upload_id": upload_id,
                    "filename": filename,
                    "sha256": sha256,
                    "size": size,
                    "ts": time.time(),
                }
            )
            if len(record.ej_files) > 50:
                record.ej_files = record.ej_files[-50:]
            self._push_event("ej", atm_id, {"upload_id": upload_id, "filename": filename})

    def store_log(
        self,
        atm_id: str,
        *,
        upload_id: str,
        log_name: str,
        sha256: str,
        size: int,
        severity: int,
    ) -> None:
        with self._lock:
            record = self._by_id.get(atm_id)
            if not record:
                return
            record.log_uploads += 1
            record.log_files.append(
                {
                    "upload_id": upload_id,
                    "log_name": log_name,
                    "sha256": sha256,
                    "size": size,
                    "severity": severity,
                    "ts": time.time(),
                }
            )
            if len(record.log_files) > 100:
                record.log_files = record.log_files[-100:]
            self._push_event(
                "log", atm_id, {"upload_id": upload_id, "log_name": log_name, "severity": severity}
            )

    def add_alert(self, atm_id: str, code: int, message: str, seq: int) -> None:
        with self._lock:
            record = self._by_id.get(atm_id)
            if not record:
                return
            entry = {"code": code, "message": message, "seq": seq, "ts": time.time()}
            record.alerts.append(entry)
            if len(record.alerts) > 100:
                record.alerts = record.alerts[-100:]
            self._push_event("alert", atm_id, entry)

    def clear_alerts(self, atm_id: str) -> int:
        with self._lock:
            record = self._by_id.get(atm_id)
            if not record:
                return 0
            n = len(record.alerts)
            record.alerts.clear()
            return n

    def set_locked(self, atm_id: str, locked: bool) -> None:
        with self._lock:
            record = self._by_id.get(atm_id)
            if record:
                record.locked = locked
                if locked:
                    record.mode = MODE_FRAUD_LOCK
                elif record.mode == MODE_FRAUD_LOCK:
                    record.mode = MODE_NORMAL

    def set_mode(self, atm_id: str, mode: int) -> None:
        with self._lock:
            record = self._by_id.get(atm_id)
            if record:
                record.mode = mode

    def note_admin(self, atm_id: str, opcode: int, payload: str, result: str) -> None:
        with self._lock:
            record = self._by_id.get(atm_id)
            if not record:
                return
            entry = {
                "opcode": opcode,
                "payload": payload,
                "result": result,
                "ts": time.time(),
            }
            record.admin_ops.append(entry)
            if len(record.admin_ops) > 100:
                record.admin_ops = record.admin_ops[-100:]
            self._push_event("admin", atm_id, entry)

    def record_fraud(
        self,
        atm_id: str,
        *,
        report_id: str,
        category: int,
        severity: int,
        detail: str,
        pan_last4: str,
        evidence_ref: str,
        seq: int,
    ) -> dict[str, Any]:
        with self._lock:
            record = self._by_id.get(atm_id)
            if not record:
                raise KeyError(atm_id)
            case_id = uuid.uuid4().hex[:12]
            action = "logged"
            if severity >= 2:
                action = "escalated"
            if severity >= 3 or category in (1, 2, 3, 6):
                action = "lock_recommended"
                record.locked = True
                record.mode = MODE_FRAUD_LOCK
            entry = {
                "report_id": report_id,
                "case_id": case_id,
                "category": category,
                "severity": severity,
                "detail": detail,
                "pan_last4": pan_last4,
                "evidence_ref": evidence_ref,
                "seq": seq,
                "action": action,
                "ts": time.time(),
            }
            record.fraud_reports.append(entry)
            if len(record.fraud_reports) > 100:
                record.fraud_reports = record.fraud_reports[-100:]
            self._fraud_cases[case_id] = {"atm_id": atm_id, **entry}
            self._push_event("fraud", atm_id, entry)
            return entry

    def list_online(self) -> list[AtmRecord]:
        with self._lock:
            return [r for r in self._by_id.values() if r.online]

    def snapshot_all(self) -> list[dict[str, Any]]:
        with self._lock:
            return [r.snapshot() for r in self._by_id.values()]

    def recent_events(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._events[-limit:])

    def fraud_cases(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._fraud_cases.values())

    def _push_event(self, kind: str, atm_id: str, payload: dict[str, Any]) -> None:
        self._events.append(
            {"ts": time.time(), "kind": kind, "atm_id": atm_id, "payload": payload}
        )
        if len(self._events) > self._max_events:
            self._events = self._events[-self._max_events :]
