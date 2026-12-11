from __future__ import annotations

import hashlib
import logging
import time
import uuid
from dataclasses import dataclass, field

from atm_monitoring.protocol.codec import FrameCodec, encode_message
from atm_monitoring.protocol.messages import (
    Alert,
    AlertAck,
    DispenseAck,
    DispenseNak,
    DispenseReq,
    EjAck,
    EjBegin,
    EjChunk,
    EjCommit,
    EjNak,
    Heartbeat,
    HeartbeatAck,
    Login,
    LoginAck,
    LoginNak,
    Logout,
    Message,
    StatusReq,
    StatusRsp,
    WithdrawAck,
    WithdrawNak,
    WithdrawReq,
)
from atm_monitoring.state.registry import MonitorRegistry
from atm_monitoring.types import AtmType, CassetteLayout

logger = logging.getLogger(__name__)


@dataclass
class EjUpload:
    upload_id: str
    total_chunks: int
    total_bytes: int
    content_sha256: str
    chunks: dict[int, bytes] = field(default_factory=dict)
    atm_id: str = ""


class SessionHandler:
    """Per-connection protocol handler for the monitoring server."""

    def __init__(
        self,
        *,
        registry: MonitorRegistry,
        expected_type: AtmType,
        channel: str = "primary",
        peer: str = "",
        writer_send,
    ) -> None:
        self.registry = registry
        self.expected_type = expected_type
        self.channel = channel  # primary | ej
        self.peer = peer
        self._send = writer_send
        self.codec = FrameCodec()
        self.atm_id: str | None = None
        self.session_id: str | None = None
        self.atm_type: AtmType | None = None
        self._ej: dict[str, EjUpload] = {}
        self.closed = False

    async def on_bytes(self, data: bytes) -> None:
        try:
            messages = self.codec.feed(data)
        except ValueError as exc:
            logger.warning("framing error from %s: %s", self.peer, exc)
            await self._reply(LoginNak(reason_code=400, reason=str(exc)))
            self.closed = True
            return
        for msg in messages:
            await self.handle(msg)

    async def handle(self, msg: Message) -> None:
        if isinstance(msg, Login):
            await self._on_login(msg)
            return
        if self.atm_id is None and not isinstance(msg, (EjBegin, EjChunk, EjCommit)):
            await self._reply(LoginNak(reason_code=401, reason="not logged in"))
            return

        if isinstance(msg, Heartbeat):
            assert self.atm_id
            self.registry.touch_heartbeat(self.atm_id, msg.seq)
            await self._reply(HeartbeatAck(seq=msg.seq))
            return
        if isinstance(msg, Logout):
            if self.atm_id:
                self.registry.unregister(self.atm_id, reason=f"code={msg.reason_code}")
            self.closed = True
            return
        if isinstance(msg, DispenseReq):
            await self._on_dispense(msg)
            return
        if isinstance(msg, WithdrawReq):
            await self._on_withdraw(msg)
            return
        if isinstance(msg, StatusReq):
            await self._on_status(msg)
            return
        if isinstance(msg, Alert):
            await self._on_alert(msg)
            return
        if isinstance(msg, (EjBegin, EjChunk, EjCommit)):
            await self._on_ej(msg)
            return
        logger.debug("ignored message %s on %s", type(msg).__name__, self.channel)

    async def _on_login(self, msg: Login) -> None:
        if self.channel == "ej":
            # EJ channel: bind to existing session by atm_id already registered
            record = self.registry.get(msg.atm_id)
            if not record or not record.online:
                await self._reply(LoginNak(reason_code=404, reason="primary session not online"))
                return
            if int(record.atm_type) != msg.atm_type:
                await self._reply(LoginNak(reason_code=409, reason="atm_type mismatch"))
                return
            self.atm_id = msg.atm_id
            self.session_id = record.session_id
            self.atm_type = record.atm_type
            await self._reply(
                LoginAck(
                    session_id=record.session_id,
                    next_seq=record.seq,
                    server_time=int(time.time()),
                )
            )
            return

        try:
            atm_type = AtmType(msg.atm_type)
        except ValueError:
            await self._reply(LoginNak(reason_code=422, reason="invalid atm_type"))
            return
        if atm_type != self.expected_type:
            await self._reply(
                LoginNak(
                    reason_code=403,
                    reason=f"wrong port for type {atm_type.name}; expected {self.expected_type.name}",
                )
            )
            return
        if msg.cassette_slots not in (int(CassetteLayout.NOTES_2), int(CassetteLayout.NOTES_4)):
            await self._reply(LoginNak(reason_code=422, reason="cassette_slots must be 2 or 4"))
            return
        if not msg.atm_id or len(msg.atm_id) > 32:
            await self._reply(LoginNak(reason_code=422, reason="invalid atm_id"))
            return

        session_id = uuid.uuid4().hex[:16]
        cassette = tuple(0 for _ in range(msg.cassette_slots))
        # Seed with full cassettes for monitoring demos
        cassette = tuple(500 for _ in range(msg.cassette_slots))
        try:
            record = self.registry.register(
                atm_id=msg.atm_id,
                atm_type=atm_type,
                session_id=session_id,
                cassette=cassette,
                resume_seq=msg.resume_seq,
                peer=self.peer,
            )
        except ValueError as exc:
            await self._reply(LoginNak(reason_code=409, reason=str(exc)))
            return

        self.atm_id = msg.atm_id
        self.session_id = session_id
        self.atm_type = atm_type
        await self._reply(
            LoginAck(
                session_id=session_id,
                next_seq=record.seq,
                server_time=int(time.time()),
            )
        )

    async def _on_dispense(self, msg: DispenseReq) -> None:
        assert self.atm_id and self.atm_type
        if self.atm_type == AtmType.DESKTOP:
            # Desktop ATMs typically go through withdraw+auth path; still allow monitored dispense
            pass
        record = self.registry.get(self.atm_id)
        if not record:
            await self._reply(
                DispenseNak(req_id=msg.req_id, seq=msg.seq, reason_code=404, reason="unknown atm")
            )
            return
        if len(msg.amounts) != len(record.cassette):
            await self._reply(
                DispenseNak(
                    req_id=msg.req_id,
                    seq=msg.seq,
                    reason_code=422,
                    reason="amount slots mismatch",
                )
            )
            return
        remaining = []
        for have, need in zip(record.cassette, msg.amounts, strict=True):
            if need < 0 or need > have:
                await self._reply(
                    DispenseNak(
                        req_id=msg.req_id,
                        seq=msg.seq,
                        reason_code=409,
                        reason="insufficient notes",
                    )
                )
                return
            remaining.append(have - need)
        new_cassette = tuple(remaining)
        self.registry.update_cassette(self.atm_id, new_cassette)
        self.registry.note_dispense(self.atm_id)
        self.registry.touch_heartbeat(self.atm_id, msg.seq)
        await self._reply(DispenseAck(req_id=msg.req_id, seq=msg.seq, remaining=new_cassette))

    async def _on_withdraw(self, msg: WithdrawReq) -> None:
        assert self.atm_id and self.atm_type
        if self.atm_type == AtmType.DISPENSER:
            await self._reply(
                WithdrawNak(
                    req_id=msg.req_id,
                    seq=msg.seq,
                    reason_code=403,
                    reason="dispenser does not support withdraw",
                )
            )
            return
        record = self.registry.get(self.atm_id)
        if not record:
            await self._reply(
                WithdrawNak(req_id=msg.req_id, seq=msg.seq, reason_code=404, reason="unknown atm")
            )
            return
        if msg.amount_cents <= 0 or msg.amount_cents % 100 != 0:
            await self._reply(
                WithdrawNak(
                    req_id=msg.req_id,
                    seq=msg.seq,
                    reason_code=422,
                    reason="amount must be whole dollars in cents",
                )
            )
            return
        # Simple note planner: $20 notes into first slot that has inventory
        notes_needed = msg.amount_cents // 2000  # assume $20 denomination
        if notes_needed == 0:
            notes_needed = 1
        plan = [0] * len(record.cassette)
        remaining_need = notes_needed
        for i, have in enumerate(record.cassette):
            take = min(have, remaining_need)
            plan[i] = take
            remaining_need -= take
            if remaining_need == 0:
                break
        if remaining_need > 0:
            await self._reply(
                WithdrawNak(
                    req_id=msg.req_id,
                    seq=msg.seq,
                    reason_code=409,
                    reason="insufficient cash",
                )
            )
            return
        auth = hashlib.sha1(f"{self.atm_id}:{msg.req_id}:{msg.seq}".encode()).hexdigest()[:8]
        self.registry.note_withdraw(self.atm_id)
        self.registry.touch_heartbeat(self.atm_id, msg.seq)
        await self._reply(
            WithdrawAck(
                req_id=msg.req_id,
                seq=msg.seq,
                auth_code=auth,
                dispense_plan=tuple(plan),
            )
        )

    async def _on_status(self, msg: StatusReq) -> None:
        assert self.atm_id and self.atm_type
        record = self.registry.get(self.atm_id)
        if not record:
            return
        await self._reply(
            StatusRsp(
                atm_id=record.atm_id,
                atm_type=int(record.atm_type),
                cassette=record.cassette,
                online=record.online,
                seq=msg.seq or record.seq,
            )
        )

    async def _on_alert(self, msg: Alert) -> None:
        assert self.atm_id
        self.registry.add_alert(self.atm_id, msg.code, msg.message, msg.seq)
        await self._reply(AlertAck(seq=msg.seq))

    async def _on_ej(self, msg: EjBegin | EjChunk | EjCommit) -> None:
        if self.channel == "primary" and self.atm_type == AtmType.DISPENSER:
            await self._reply(
                EjNak(
                    upload_id=getattr(msg, "upload_id", ""),
                    reason_code=403,
                    reason="dispenser has no EJ channel",
                )
            )
            return
        if isinstance(msg, EjBegin):
            self._ej[msg.upload_id] = EjUpload(
                upload_id=msg.upload_id,
                total_chunks=msg.total_chunks,
                total_bytes=msg.total_bytes,
                content_sha256=msg.content_sha256,
                atm_id=self.atm_id or "",
            )
            await self._reply(EjAck(upload_id=msg.upload_id, status="partial"))
            return
        if isinstance(msg, EjChunk):
            upload = self._ej.get(msg.upload_id)
            if not upload:
                await self._reply(
                    EjNak(upload_id=msg.upload_id, reason_code=404, reason="unknown upload")
                )
                return
            upload.chunks[msg.chunk_index] = msg.data
            await self._reply(EjAck(upload_id=msg.upload_id, status="partial"))
            return
        if isinstance(msg, EjCommit):
            upload = self._ej.get(msg.upload_id)
            if not upload:
                await self._reply(
                    EjNak(upload_id=msg.upload_id, reason_code=404, reason="unknown upload")
                )
                return
            if len(upload.chunks) != upload.total_chunks:
                await self._reply(
                    EjNak(upload_id=msg.upload_id, reason_code=409, reason="missing chunks")
                )
                return
            blob = b"".join(upload.chunks[i] for i in sorted(upload.chunks))
            if len(blob) != upload.total_bytes:
                await self._reply(
                    EjNak(upload_id=msg.upload_id, reason_code=409, reason="byte length mismatch")
                )
                return
            digest = hashlib.sha256(blob).hexdigest()
            if digest != upload.content_sha256:
                await self._reply(
                    EjNak(upload_id=msg.upload_id, reason_code=409, reason="sha256 mismatch")
                )
                return
            if self.atm_id:
                self.registry.note_ej(self.atm_id)
            del self._ej[msg.upload_id]
            await self._reply(EjAck(upload_id=msg.upload_id, status="accepted"))

    async def _reply(self, msg: Message) -> None:
        await self._send(encode_message(msg))

    async def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        if self.atm_id and self.channel == "primary":
            self.registry.unregister(self.atm_id, reason="disconnect")
