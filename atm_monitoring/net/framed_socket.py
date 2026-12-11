"""Blocking length-prefixed frame I/O over a raw socket.

This layer is intentionally synchronous (``socket.socket`` + ``recv``/``sendall``).
Moving the stack to asyncio later means replacing this module and every caller
that assumes thread-blocking reads — not a drop-in ``async def`` rename.
"""

from __future__ import annotations

import logging
import socket
import struct
import threading
from typing import BinaryIO

from atm_monitoring.net.errors import ConnectionClosed, ProtocolError
from atm_monitoring.protocol.codec import decode_message, encode_message
from atm_monitoring.protocol.messages import Message

logger = logging.getLogger(__name__)

LENGTH_HDR = struct.Struct("!I")


def recv_exact(sock: socket.socket, n: int) -> bytes:
    """Read exactly *n* bytes or raise ConnectionClosed."""
    chunks: list[bytes] = []
    remaining = n
    while remaining > 0:
        try:
            chunk = sock.recv(remaining)
        except TimeoutError as exc:
            raise ProtocolError("socket recv timed out") from exc
        except OSError as exc:
            raise ConnectionClosed(f"recv failed: {exc}") from exc
        if not chunk:
            raise ConnectionClosed("peer closed during recv_exact")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def send_all(sock: socket.socket, data: bytes) -> None:
    try:
        sock.sendall(data)
    except OSError as exc:
        raise ConnectionClosed(f"send failed: {exc}") from exc


class FramedSocket:
    """Thread-safe blocking framed connection.

    Writes are serialized with a lock so multiple worker threads on one ATM
    connection (heartbeat vs log upload) do not interleave frames.
    """

    def __init__(
        self,
        sock: socket.socket,
        *,
        peer: str = "",
        read_timeout: float | None = 60.0,
    ) -> None:
        self.sock = sock
        self.peer = peer or _peer_name(sock)
        self._write_lock = threading.RLock()
        self._read_lock = threading.RLock()
        self._closed = False
        if read_timeout is not None:
            sock.settimeout(read_timeout)

    @classmethod
    def connect(
        cls,
        host: str,
        port: int,
        *,
        connect_timeout: float = 10.0,
        read_timeout: float | None = 60.0,
    ) -> FramedSocket:
        sock = socket.create_connection((host, port), timeout=connect_timeout)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        return cls(sock, peer=f"{host}:{port}", read_timeout=read_timeout)

    def send_message(self, msg: Message) -> None:
        if self._closed:
            raise ConnectionClosed("socket already closed")
        payload = encode_message(msg)
        with self._write_lock:
            send_all(self.sock, payload)

    def recv_message(self) -> Message:
        """Blocking read of one complete framed message."""
        if self._closed:
            raise ConnectionClosed("socket already closed")
        with self._read_lock:
            # Drain any leftover complete frames first (should be rare)
            # Prefer wire length header for strict sync framing.
            header = recv_exact(self.sock, 4)
            (length,) = LENGTH_HDR.unpack(header)
            if length < 1 or length > 1_000_000:
                raise ProtocolError(f"invalid frame length {length}")
            body = recv_exact(self.sock, length)
            return decode_message(body)

    def recv_message_deadline(self, timeout: float) -> Message:
        """Temporarily override socket timeout for one read."""
        previous = self.sock.gettimeout()
        self.sock.settimeout(timeout)
        try:
            return self.recv_message()
        except socket.timeout as exc:
            raise ProtocolError(f"recv timed out after {timeout}s") from exc
        finally:
            self.sock.settimeout(previous)

    def fileno(self) -> int:
        return self.sock.fileno()

    def close(self) -> None:
        self._closed = True
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass

    @property
    def closed(self) -> bool:
        return self._closed

    def makefile(self) -> BinaryIO:
        return self.sock.makefile("rwb", buffering=0)


def _peer_name(sock: socket.socket) -> str:
    try:
        peer = sock.getpeername()
        return f"{peer[0]}:{peer[1]}"
    except OSError:
        return "unknown"
