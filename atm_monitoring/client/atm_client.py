from __future__ import annotations

import asyncio
import hashlib
import logging
import uuid
from typing import Any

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
from atm_monitoring.types import DEFAULT_EJ_PORTS, DEFAULT_PORTS, AtmType

logger = logging.getLogger(__name__)


class AtmClient:
    """TCP client that registers an ATM with the monitoring server."""

    def __init__(
        self,
        *,
        atm_id: str,
        atm_type: AtmType,
        host: str = "127.0.0.1",
        port: int | None = None,
        ej_port: int | None = None,
        cassette_slots: int = 4,
    ) -> None:
        self.atm_id = atm_id
        self.atm_type = atm_type
        self.host = host
        self.port = port if port is not None else DEFAULT_PORTS[atm_type]
        default_ej = DEFAULT_EJ_PORTS.get(atm_type)
        self.ej_port = ej_port if ej_port is not None else default_ej
        self.cassette_slots = cassette_slots
        self.session_id: str | None = None
        self.seq = 0
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._ej_reader: asyncio.StreamReader | None = None
        self._ej_writer: asyncio.StreamWriter | None = None
        self._codec = FrameCodec()
        self._ej_codec = FrameCodec()
        self._pending: asyncio.Queue[Message] = asyncio.Queue()
        self._reader_task: asyncio.Task | None = None
        self._ej_reader_task: asyncio.Task | None = None
        self.logged_in = False

    async def connect(self) -> None:
        self._reader, self._writer = await asyncio.open_connection(self.host, self.port)
        self._reader_task = asyncio.create_task(self._read_loop(self._reader, self._codec, "primary"))
        logger.info("connected %s -> %s:%s", self.atm_id, self.host, self.port)

    async def connect_ej(self) -> None:
        if self.ej_port is None:
            raise RuntimeError(f"{self.atm_type.name} has no EJ port")
        if not self.logged_in:
            raise RuntimeError("login on primary first")
        self._ej_reader, self._ej_writer = await asyncio.open_connection(self.host, self.ej_port)
        self._ej_reader_task = asyncio.create_task(
            self._read_loop(self._ej_reader, self._ej_codec, "ej")
        )
        # Re-login on EJ channel to bind
        ack = await self._request(
            Login(
                atm_id=self.atm_id,
                atm_type=int(self.atm_type),
                resume_seq=self.seq,
                cassette_slots=self.cassette_slots,
            ),
            writer=self._ej_writer,
            expect=(LoginAck, LoginNak),
        )
        if isinstance(ack, LoginNak):
            raise RuntimeError(f"EJ login failed: {ack.reason}")
        logger.info("EJ connected %s -> %s:%s", self.atm_id, self.host, self.ej_port)

    async def login(self) -> LoginAck:
        resp = await self._request(
            Login(
                atm_id=self.atm_id,
                atm_type=int(self.atm_type),
                resume_seq=self.seq,
                cassette_slots=self.cassette_slots,
            ),
            expect=(LoginAck, LoginNak),
        )
        if isinstance(resp, LoginNak):
            raise RuntimeError(f"login failed ({resp.reason_code}): {resp.reason}")
        assert isinstance(resp, LoginAck)
        self.session_id = resp.session_id
        self.seq = resp.next_seq
        self.logged_in = True
        return resp

    async def heartbeat(self) -> HeartbeatAck:
        self.seq += 1
        resp = await self._request(Heartbeat(seq=self.seq), expect=(HeartbeatAck,))
        assert isinstance(resp, HeartbeatAck)
        return resp

    async def status(self) -> StatusRsp:
        resp = await self._request(StatusReq(seq=self.seq), expect=(StatusRsp,))
        assert isinstance(resp, StatusRsp)
        return resp

    async def dispense(self, amounts: tuple[int, ...], req_id: str | None = None) -> DispenseAck:
        self.seq += 1
        rid = req_id or uuid.uuid4().hex[:12]
        resp = await self._request(
            DispenseReq(req_id=rid, amounts=amounts, seq=self.seq),
            expect=(DispenseAck, DispenseNak),
        )
        if isinstance(resp, DispenseNak):
            raise RuntimeError(f"dispense nak: {resp.reason}")
        assert isinstance(resp, DispenseAck)
        return resp

    async def withdraw(
        self, amount_cents: int, card_pan_last4: str = "1234", req_id: str | None = None
    ) -> WithdrawAck:
        self.seq += 1
        rid = req_id or uuid.uuid4().hex[:12]
        resp = await self._request(
            WithdrawReq(
                req_id=rid,
                card_pan_last4=card_pan_last4,
                amount_cents=amount_cents,
                seq=self.seq,
            ),
            expect=(WithdrawAck, WithdrawNak),
        )
        if isinstance(resp, WithdrawNak):
            raise RuntimeError(f"withdraw nak: {resp.reason}")
        assert isinstance(resp, WithdrawAck)
        return resp

    async def alert(self, code: int, message: str) -> AlertAck:
        self.seq += 1
        resp = await self._request(
            Alert(atm_id=self.atm_id, code=code, message=message, seq=self.seq),
            expect=(AlertAck,),
        )
        assert isinstance(resp, AlertAck)
        return resp

    async def upload_ej(self, content: bytes, chunk_size: int = 1024) -> EjAck:
        if self._ej_writer is None:
            await self.connect_ej()
        assert self._ej_writer is not None
        upload_id = uuid.uuid4().hex[:12]
        chunks = [content[i : i + chunk_size] for i in range(0, len(content) or 1, chunk_size)]
        if not content:
            chunks = [b""]
        digest = hashlib.sha256(content).hexdigest()
        begin_resp = await self._request(
            EjBegin(
                upload_id=upload_id,
                total_chunks=len(chunks),
                total_bytes=len(content),
                content_sha256=digest,
            ),
            writer=self._ej_writer,
            expect=(EjAck, EjNak),
        )
        if isinstance(begin_resp, EjNak):
            raise RuntimeError(f"ej begin nak: {begin_resp.reason}")
        for idx, chunk in enumerate(chunks):
            resp = await self._request(
                EjChunk(upload_id=upload_id, chunk_index=idx, data=chunk),
                writer=self._ej_writer,
                expect=(EjAck, EjNak),
            )
            if isinstance(resp, EjNak):
                raise RuntimeError(f"ej chunk nak: {resp.reason}")
        commit_resp = await self._request(
            EjCommit(upload_id=upload_id),
            writer=self._ej_writer,
            expect=(EjAck, EjNak),
        )
        if isinstance(commit_resp, EjNak):
            raise RuntimeError(f"ej commit nak: {commit_resp.reason}")
        assert isinstance(commit_resp, EjAck)
        return commit_resp

    async def logout(self) -> None:
        if self._writer and not self._writer.is_closing():
            await self._send(Logout(reason_code=0))
        self.logged_in = False

    async def close(self) -> None:
        for task in (self._reader_task, self._ej_reader_task):
            if task:
                task.cancel()
        for writer in (self._writer, self._ej_writer):
            if writer is None:
                continue
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass
        self._writer = None
        self._ej_writer = None

    async def _read_loop(
        self, reader: asyncio.StreamReader, codec: FrameCodec, channel: str
    ) -> None:
        try:
            while True:
                data = await reader.read(65536)
                if not data:
                    break
                for msg in codec.feed(data):
                    await self._pending.put(msg)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.debug("client read loop %s ended: %s", channel, exc)

    async def _send(self, msg: Message, writer: asyncio.StreamWriter | None = None) -> None:
        w = writer or self._writer
        if w is None:
            raise RuntimeError("not connected")
        w.write(encode_message(msg))
        await w.drain()

    async def _request(
        self,
        msg: Message,
        *,
        expect: tuple[type, ...],
        writer: asyncio.StreamWriter | None = None,
        timeout: float = 5.0,
    ) -> Message:
        await self._send(msg, writer=writer)
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise TimeoutError(f"no response for {type(msg).__name__}")
            try:
                resp = await asyncio.wait_for(self._pending.get(), timeout=remaining)
            except TimeoutError as exc:
                raise TimeoutError(f"no response for {type(msg).__name__}") from exc
            if isinstance(resp, expect):
                return resp
            # Unexpected — requeue? drop for simplicity in demo
            logger.debug("unexpected response %s while waiting for %s", type(resp), expect)

    def info(self) -> dict[str, Any]:
        return {
            "atm_id": self.atm_id,
            "atm_type": self.atm_type.name.lower(),
            "host": self.host,
            "port": self.port,
            "ej_port": self.ej_port,
            "session_id": self.session_id,
            "logged_in": self.logged_in,
        }
