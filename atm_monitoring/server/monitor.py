from __future__ import annotations

import logging
import socket
import socketserver
import threading
from typing import Any

from atm_monitoring.net.framed_socket import FramedSocket
from atm_monitoring.server.session import SessionHandler
from atm_monitoring.server.uploads.chunked import UploadStore
from atm_monitoring.state.registry import MonitorRegistry
from atm_monitoring.types import DEFAULT_EJ_PORTS, DEFAULT_PORTS, AtmType

logger = logging.getLogger(__name__)


class _ThreadedTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.monitor_ctx: dict[str, Any] = kwargs.pop("monitor_ctx")
        super().__init__(*args, **kwargs)


class _AtmRequestHandler(socketserver.BaseRequestHandler):
    """One TCP connection; runs SessionHandler.serve() on the request thread."""

    def handle(self) -> None:
        server: _ThreadedTCPServer = self.server  # type: ignore[assignment]
        ctx = server.monitor_ctx
        sock: socket.socket = self.request
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        peer = f"{self.client_address[0]}:{self.client_address[1]}"
        framed = FramedSocket(sock, peer=peer, read_timeout=ctx.get("read_timeout", 120.0))
        session = SessionHandler(
            framed,
            registry=ctx["registry"],
            uploads=ctx["uploads"],
            expected_type=ctx["atm_type"],
            channel=ctx["channel"],
        )
        logger.info(
            "connect %s channel=%s type=%s",
            peer,
            ctx["channel"],
            ctx["atm_type"].name,
        )
        try:
            session.serve()
        finally:
            logger.info("disconnect %s channel=%s", peer, ctx["channel"])


class MonitorServer:
    """Multi-port ATM monitoring server using ``socketserver.ThreadingTCPServer``.

    Each ATM type binds a dedicated primary port; withdrawal/desktop also bind
    an EJ side-channel. All I/O is blocking; concurrency is OS threads — not
    asyncio. Converting this to async later requires replacing ``socketserver``,
    ``FramedSocket``, and the threaded accept model (typically with ``asyncio``
    streams or another event-loop library).
    """

    def __init__(
        self,
        *,
        host: str = "127.0.0.1",
        ports: dict[AtmType, int] | None = None,
        ej_ports: dict[AtmType, int | None] | None = None,
        registry: MonitorRegistry | None = None,
        uploads: UploadStore | None = None,
        read_timeout: float = 120.0,
    ) -> None:
        self.host = host
        self.ports = dict(ports or DEFAULT_PORTS)
        self.ej_ports = dict(ej_ports if ej_ports is not None else DEFAULT_EJ_PORTS)
        self.registry = registry or MonitorRegistry()
        self.uploads = uploads or UploadStore()
        self.read_timeout = read_timeout
        self._servers: list[_ThreadedTCPServer] = []
        self._threads: list[threading.Thread] = []
        self._started = False

    def start(self) -> None:
        if self._started:
            return
        for atm_type, port in self.ports.items():
            self._bind(atm_type, port, channel="primary")
        for atm_type, port in self.ej_ports.items():
            if port is None:
                continue
            self._bind(atm_type, port, channel="ej")
        self._started = True

    def _bind(self, atm_type: AtmType, port: int, *, channel: str) -> None:
        ctx = {
            "registry": self.registry,
            "uploads": self.uploads,
            "atm_type": atm_type,
            "channel": channel,
            "read_timeout": self.read_timeout,
        }
        server = _ThreadedTCPServer(
            (self.host, port),
            _AtmRequestHandler,
            monitor_ctx=ctx,
        )
        # If port was 0, capture the ephemeral assignment.
        bound_port = server.server_address[1]
        if channel == "primary":
            self.ports[atm_type] = bound_port
        else:
            self.ej_ports[atm_type] = bound_port
        thread = threading.Thread(
            target=server.serve_forever,
            name=f"atm-{channel}-{atm_type.name.lower()}-{bound_port}",
            daemon=True,
        )
        thread.start()
        self._servers.append(server)
        self._threads.append(thread)
        logger.info(
            "listening %s %s on %s:%s",
            channel,
            atm_type.name.lower(),
            self.host,
            bound_port,
        )

    def serve_forever(self) -> None:
        """Block the calling thread until stop() is invoked from elsewhere."""
        if not self._started:
            self.start()
        stop = threading.Event()
        try:
            stop.wait()
        except KeyboardInterrupt:
            pass

    def stop(self) -> None:
        for server in self._servers:
            server.shutdown()
            server.server_close()
        self._servers.clear()
        self._threads.clear()
        self._started = False

    def endpoints(self) -> dict[str, Any]:
        return {
            "host": self.host,
            "primary": {t.name.lower(): p for t, p in self.ports.items()},
            "ej": {t.name.lower(): p for t, p in self.ej_ports.items() if p is not None},
            "transport": "socketserver.ThreadingTCPServer",
        }

    def __enter__(self) -> MonitorServer:
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()
