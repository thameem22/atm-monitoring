from __future__ import annotations

import time
from dataclasses import dataclass, field
from threading import RLock
from typing import Any

from atm_monitoring.types import AtmType


@dataclass
class AtmRecord:
    atm_id: str
    atm_type: AtmType
    session_id: str
    cassette: tuple[int, ...]
    seq: int = 0
    online: bool = True
    last_heartbeat: float = field(default_factory=time.time)
    connected_at: float = field(default_factory=time.time)
    peer: str = ""
    alerts: list[dict[str, Any]] = field(default_factory=list)
    dispense_count: int = 0
    withdraw_count: int = 0
    ej_uploads: int = 0

    def snapshot(self) -> dict[str, Any]:
        return {
            "atm_id": self.atm_id,
            "atm_type": int(self.atm_type),
            "atm_type_name": self.atm_type.name.lower(),
            "session_id": self.session_id,
            "cassette": list(self.cassette),
            "seq": self.seq,
            "online": self.online,
            "last_heartbeat": self.last_heartbeat,
            "connected_at": self.connected_at,
            "peer": self.peer,
            "dispense_count": self.dispense_count,
            "withdraw_count": self.withdraw_count,
            "ej_uploads": self.ej_uploads,
            "alert_count": len(self.alerts),
        }


class MonitorRegistry:
    """Thread-safe in-memory monitor state for connected ATMs."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._by_id: dict[str, AtmRecord] = {}
        self._by_session: dict[str, str] = {}
        self._events: list[dict[str, Any]] = []
        self._max_events = 5000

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

    def touch_heartbeat(self, atm_id: str, seq: int) -> None:
        with self._lock:
            record = self._by_id.get(atm_id)
            if not record:
                return
            record.last_heartbeat = time.time()
            record.seq = max(record.seq, seq)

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

    def note_ej(self, atm_id: str) -> None:
        with self._lock:
            record = self._by_id.get(atm_id)
            if record:
                record.ej_uploads += 1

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

    def list_online(self) -> list[AtmRecord]:
        with self._lock:
            return [r for r in self._by_id.values() if r.online]

    def snapshot_all(self) -> list[dict[str, Any]]:
        with self._lock:
            return [r.snapshot() for r in self._by_id.values()]

    def recent_events(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._events[-limit:])

    def _push_event(self, kind: str, atm_id: str, payload: dict[str, Any]) -> None:
        self._events.append(
            {"ts": time.time(), "kind": kind, "atm_id": atm_id, "payload": payload}
        )
        if len(self._events) > self._max_events:
            self._events = self._events[-self._max_events :]
