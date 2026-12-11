"""Build electronic journal payloads locally before EJ upload."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field


@dataclass
class JournalEntry:
    kind: str
    fields: dict
    ts: float = field(default_factory=time.time)

    def render(self) -> str:
        payload = {"ts": self.ts, "kind": self.kind, **self.fields}
        return json.dumps(payload, separators=(",", ":"), sort_keys=True)


@dataclass
class JournalBuilder:
    atm_id: str
    entries: list[JournalEntry] = field(default_factory=list)
    max_entries: int = 5000

    def add(self, kind: str, **fields: object) -> JournalEntry:
        entry = JournalEntry(kind=kind, fields=dict(fields))
        self.entries.append(entry)
        if len(self.entries) > self.max_entries:
            self.entries = self.entries[-self.max_entries :]
        return entry

    def dispense(self, req_id: str, amounts: list[int]) -> JournalEntry:
        return self.add("dispense", req_id=req_id, amounts=amounts)

    def withdraw(self, req_id: str, amount_cents: int, pan_last4: str) -> JournalEntry:
        return self.add(
            "withdraw", req_id=req_id, amount_cents=amount_cents, pan_last4=pan_last4
        )

    def admin(self, opcode: str, result: str) -> JournalEntry:
        return self.add("admin", opcode=opcode, result=result)

    def fraud(self, category: str, detail: str) -> JournalEntry:
        return self.add("fraud", category=category, detail=detail)

    def render(self) -> bytes:
        header = f"# EJ atm_id={self.atm_id} entries={len(self.entries)}\n"
        body = "\n".join(e.render() for e in self.entries) + ("\n" if self.entries else "")
        return (header + body).encode("utf-8")

    def clear(self) -> None:
        self.entries.clear()
