from __future__ import annotations

import logging
import time
import uuid

from atm_monitoring.net.errors import ConnectionClosed, ProtocolError
from atm_monitoring.net.framed_socket import FramedSocket
from atm_monitoring.protocol.messages import (
    AdminReq,
    Alert,
    AlertAck,
    DispenseReq,
    EjBegin,
    EjChunk,
    EjCommit,
    FraudReport,
    Heartbeat,
    HeartbeatAck,
    LogBegin,
    LogChunk,
    LogCommit,
    Login,
    LoginAck,
    LoginNak,
    Logout,
    Message,
    StatusReq,
    StatusRsp,
    WithdrawReq,
)
from atm_monitoring.server.handlers.admin_fraud import handle_admin, handle_fraud
from atm_monitoring.server.handlers.cash import handle_dispense, handle_withdraw
from atm_monitoring.server.handlers.ej_logs import handle_ej, handle_log
from atm_monitoring.server.uploads.chunked import UploadStore
from atm_monitoring.state.registry import MonitorRegistry
from atm_monitoring.types import AtmType, CassetteLayout

logger = logging.getLogger(__name__)


class SessionHandler:
    """Blocking per-connection protocol loop for the monitoring server."""

    def __init__(
        self,
        framed: FramedSocket,
        *,
        registry: MonitorRegistry,
        uploads: UploadStore,
        expected_type: AtmType,
        channel: str = "primary",
    ) -> None:
        self.framed = framed
        self.registry = registry
        self.uploads = uploads
        self.expected_type = expected_type
        self.channel = channel
        self.atm_id: str | None = None
        self.session_id: str | None = None
        self.atm_type: AtmType | None = None
        self.closed = False

    def serve(self) -> None:
        """Read/dispatch until disconnect. Runs on a worker thread."""
        try:
            while not self.closed:
                try:
                    msg = self.framed.recv_message()
                except ConnectionClosed:
                    break
                except ProtocolError as exc:
                    logger.warning("protocol error from %s: %s", self.framed.peer, exc)
                    self._reply(LoginNak(reason_code=400, reason=str(exc)))
                    break
                self.handle(msg)
        finally:
            self.close()

    def handle(self, msg: Message) -> None:
        if isinstance(msg, Login):
            self._on_login(msg)
            return
        if self.atm_id is None and not isinstance(
            msg, (EjBegin, EjChunk, EjCommit, LogBegin, LogChunk, LogCommit)
        ):
            self._reply(LoginNak(reason_code=401, reason="not logged in"))
            return

        if isinstance(msg, Heartbeat):
            assert self.atm_id
            self.registry.touch_heartbeat(
                self.atm_id,
                msg.seq,
                uptime_sec=msg.uptime_sec,
                cpu_load_pct=msg.cpu_load_pct,
            )
            self._reply(HeartbeatAck(seq=msg.seq, server_time=int(time.time())))
            return
        if isinstance(msg, Logout):
            if self.atm_id:
                self.registry.unregister(self.atm_id, reason=f"code={msg.reason_code}")
            self.closed = True
            return
        if isinstance(msg, DispenseReq):
            assert self.atm_id and self.atm_type
            self._reply(handle_dispense(self.registry, self.atm_id, self.atm_type, msg))
            return
        if isinstance(msg, WithdrawReq):
            assert self.atm_id and self.atm_type
            self._reply(handle_withdraw(self.registry, self.atm_id, self.atm_type, msg))
            return
        if isinstance(msg, StatusReq):
            self._on_status(msg)
            return
        if isinstance(msg, Alert):
            assert self.atm_id
            self.registry.add_alert(self.atm_id, msg.code, msg.message, msg.seq)
            self._reply(AlertAck(seq=msg.seq))
            return
        if isinstance(msg, (EjBegin, EjChunk, EjCommit)):
            self._reply(
                handle_ej(
                    self.registry,
                    self.uploads,
                    self.atm_id,
                    self.atm_type,
                    self.channel,
                    msg,
                )
            )
            return
        if isinstance(msg, (LogBegin, LogChunk, LogCommit)):
            self._reply(handle_log(self.registry, self.uploads, self.atm_id, msg))
            return
        if isinstance(msg, AdminReq):
            assert self.atm_id
            self._reply(handle_admin(self.registry, self.atm_id, msg))
            return
        if isinstance(msg, FraudReport):
            assert self.atm_id
            self._reply(handle_fraud(self.registry, self.atm_id, msg))
            return
        logger.debug("ignored message %s on %s", type(msg).__name__, self.channel)

    def _on_login(self, msg: Login) -> None:
        if self.channel == "ej":
            record = self.registry.get(msg.atm_id)
            if not record or not record.online:
                self._reply(LoginNak(reason_code=404, reason="primary session not online"))
                return
            if int(record.atm_type) != msg.atm_type:
                self._reply(LoginNak(reason_code=409, reason="atm_type mismatch"))
                return
            self.atm_id = msg.atm_id
            self.session_id = record.session_id
            self.atm_type = record.atm_type
            self._reply(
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
            self._reply(LoginNak(reason_code=422, reason="invalid atm_type"))
            return
        if atm_type != self.expected_type:
            self._reply(
                LoginNak(
                    reason_code=403,
                    reason=(
                        f"wrong port for type {atm_type.name}; "
                        f"expected {self.expected_type.name}"
                    ),
                )
            )
            return
        if msg.cassette_slots not in (int(CassetteLayout.NOTES_2), int(CassetteLayout.NOTES_4)):
            self._reply(LoginNak(reason_code=422, reason="cassette_slots must be 2 or 4"))
            return
        if not msg.atm_id or len(msg.atm_id) > 32:
            self._reply(LoginNak(reason_code=422, reason="invalid atm_id"))
            return

        session_id = uuid.uuid4().hex[:16]
        cassette = tuple(500 for _ in range(msg.cassette_slots))
        try:
            record = self.registry.register(
                atm_id=msg.atm_id,
                atm_type=atm_type,
                session_id=session_id,
                cassette=cassette,
                resume_seq=msg.resume_seq,
                peer=self.framed.peer,
            )
        except ValueError as exc:
            self._reply(LoginNak(reason_code=409, reason=str(exc)))
            return

        self.atm_id = msg.atm_id
        self.session_id = session_id
        self.atm_type = atm_type
        self._reply(
            LoginAck(
                session_id=session_id,
                next_seq=record.seq,
                server_time=int(time.time()),
            )
        )

    def _on_status(self, msg: StatusReq) -> None:
        assert self.atm_id and self.atm_type
        record = self.registry.get(self.atm_id)
        if not record:
            return
        self._reply(
            StatusRsp(
                atm_id=record.atm_id,
                atm_type=int(record.atm_type),
                cassette=record.cassette,
                online=record.online,
                locked=record.locked,
                mode=record.mode,
                seq=msg.seq or record.seq,
                alert_count=len(record.alerts),
                fraud_count=len(record.fraud_reports),
                ej_uploads=record.ej_uploads,
                log_uploads=record.log_uploads,
            )
        )

    def _reply(self, msg: Message) -> None:
        try:
            self.framed.send_message(msg)
        except ConnectionClosed:
            self.closed = True

    def close(self) -> None:
        if self.closed and self.atm_id is None:
            return
        was_open = not self.closed
        self.closed = True
        if was_open and self.atm_id and self.channel == "primary":
            self.registry.unregister(self.atm_id, reason="disconnect")
        self.framed.close()
