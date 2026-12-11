"""Blocking request/response TCP session used by all client ops."""

from __future__ import annotations

import logging
import threading
import time
from typing import TypeVar

from atm_monitoring.net.errors import ConnectionClosed, ProtocolError
from atm_monitoring.net.framed_socket import FramedSocket
from atm_monitoring.protocol.messages import (
    Login,
    LoginAck,
    LoginNak,
    Logout,
    Message,
)
from atm_client.config import ClientConfig
from atm_client.errors import LoginError, NotConnectedError

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=Message)


class SyncConnection:
    """One blocking framed socket with a mutual-exclusion request lock.

    All ops share this connection. The lock ensures request/response pairing
    under multi-threaded client workers (heartbeat thread + main thread).
    """

    def __init__(self, config: ClientConfig) -> None:
        self.config = config
        self._sock: FramedSocket | None = None
        self._ej_sock: FramedSocket | None = None
        self._lock = threading.RLock()
        self._ej_lock = threading.RLock()
        self.session_id: str | None = None
        self.seq = 0
        self.logged_in = False
        self.started_at = time.time()

    @property
    def uptime_sec(self) -> int:
        return int(time.time() - self.started_at)

    def connect(self) -> None:
        host, port = self.config.primary_endpoint
        self._sock = FramedSocket.connect(
            host,
            port,
            connect_timeout=self.config.connect_timeout,
            read_timeout=self.config.read_timeout,
        )
        logger.info("primary connected %s -> %s:%s", self.config.atm_id, host, port)

    def connect_ej(self) -> None:
        if self.config.ej_endpoint is None:
            raise NotConnectedError(f"{self.config.atm_type.name} has no EJ port")
        if not self.logged_in:
            raise NotConnectedError("login on primary first")
        host, port = self.config.ej_endpoint
        self._ej_sock = FramedSocket.connect(
            host,
            port,
            connect_timeout=self.config.connect_timeout,
            read_timeout=self.config.read_timeout,
        )
        ack = self.request(
            Login(
                atm_id=self.config.atm_id,
                atm_type=int(self.config.atm_type),
                resume_seq=self.seq,
                cassette_slots=self.config.cassette_slots,
            ),
            expect=(LoginAck, LoginNak),
            channel="ej",
        )
        if isinstance(ack, LoginNak):
            raise LoginError(ack.reason_code, ack.reason)
        logger.info("EJ connected %s -> %s:%s", self.config.atm_id, host, port)

    def ensure_ej(self) -> None:
        if self._ej_sock is None:
            self.connect_ej()

    def login(self) -> LoginAck:
        resp = self.request(
            Login(
                atm_id=self.config.atm_id,
                atm_type=int(self.config.atm_type),
                resume_seq=self.seq,
                cassette_slots=self.config.cassette_slots,
            ),
            expect=(LoginAck, LoginNak),
        )
        if isinstance(resp, LoginNak):
            raise LoginError(resp.reason_code, resp.reason)
        assert isinstance(resp, LoginAck)
        self.session_id = resp.session_id
        self.seq = resp.next_seq
        self.logged_in = True
        return resp

    def next_seq(self) -> int:
        with self._lock:
            self.seq += 1
            return self.seq

    def request(
        self,
        msg: Message,
        *,
        expect: tuple[type, ...],
        channel: str = "primary",
        timeout: float | None = None,
    ) -> Message:
        sock = self._ej_sock if channel == "ej" else self._sock
        lock = self._ej_lock if channel == "ej" else self._lock
        if sock is None:
            raise NotConnectedError(f"{channel} not connected")
        with lock:
            sock.send_message(msg)
            if timeout is not None:
                resp = sock.recv_message_deadline(timeout)
            else:
                resp = sock.recv_message()
            if not isinstance(resp, expect):
                raise ProtocolError(
                    f"expected {[t.__name__ for t in expect]}, got {type(resp).__name__}"
                )
            return resp

    def send_only(self, msg: Message, *, channel: str = "primary") -> None:
        sock = self._ej_sock if channel == "ej" else self._sock
        lock = self._ej_lock if channel == "ej" else self._lock
        if sock is None:
            raise NotConnectedError(f"{channel} not connected")
        with lock:
            sock.send_message(msg)

    def logout(self) -> None:
        if self._sock and self.logged_in:
            try:
                self.send_only(Logout(reason_code=0))
            except (ConnectionClosed, OSError):
                pass
        self.logged_in = False

    def close(self) -> None:
        for sock in (self._sock, self._ej_sock):
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
        self._sock = None
        self._ej_sock = None
        self.logged_in = False
