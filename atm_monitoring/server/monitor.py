from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Coroutine
from typing import Any

from atm_monitoring.server.session import SessionHandler
from atm_monitoring.state.registry import MonitorRegistry
from atm_monitoring.types import DEFAULT_EJ_PORTS, DEFAULT_PORTS, AtmType

logger = logging.getLogger(__name__)

SendFn = Callable[[bytes], Coroutine[Any, Any, None]]


class MonitorServer:
    """Multi-port ATM monitoring server.

    Each ATM type has its own primary TCP listener. Withdrawal and desktop
    types also get an EJ side-channel listener.
    """

    def __init__(
        self,
        *,
        host: str = "127.0.0.1",
        ports: dict[AtmType, int] | None = None,
        ej_ports: dict[AtmType, int | None] | None = None,
        registry: MonitorRegistry | None = None,
    ) -> None:
        self.host = host
        self.ports = dict(ports or DEFAULT_PORTS)
        self.ej_ports = dict(ej_ports if ej_ports is not None else DEFAULT_EJ_PORTS)
        self.registry = registry or MonitorRegistry()
        self._servers: list[asyncio.Server] = []
        self._sessions: set[SessionHandler] = set()

    async def start(self) -> None:
        for atm_type, port in self.ports.items():
            server = await asyncio.start_server(
                self._make_handler(atm_type, channel="primary"),
                self.host,
                port,
            )
            self._servers.append(server)
            logger.info(
                "listening primary %s on %s:%s",
                atm_type.name.lower(),
                self.host,
                port,
            )
        for atm_type, port in self.ej_ports.items():
            if port is None:
                continue
            server = await asyncio.start_server(
                self._make_handler(atm_type, channel="ej"),
                self.host,
                port,
            )
            self._servers.append(server)
            logger.info(
                "listening ej %s on %s:%s",
                atm_type.name.lower(),
                self.host,
                port,
            )

    def _make_handler(self, atm_type: AtmType, channel: str):
        async def _on_connect(
            reader: asyncio.StreamReader, writer: asyncio.StreamWriter
        ) -> None:
            peer = writer.get_extra_info("peername")
            peer_s = f"{peer[0]}:{peer[1]}" if peer else "unknown"
            write_lock = asyncio.Lock()

            async def send(data: bytes) -> None:
                async with write_lock:
                    writer.write(data)
                    await writer.drain()

            session = SessionHandler(
                registry=self.registry,
                expected_type=atm_type,
                channel=channel,
                peer=peer_s,
                writer_send=send,
            )
            self._sessions.add(session)
            logger.info("connect %s channel=%s type=%s", peer_s, channel, atm_type.name)
            try:
                while not session.closed:
                    data = await reader.read(65536)
                    if not data:
                        break
                    await session.on_bytes(data)
            except (ConnectionResetError, asyncio.IncompleteReadError) as exc:
                logger.debug("connection error %s: %s", peer_s, exc)
            finally:
                await session.close()
                self._sessions.discard(session)
                try:
                    writer.close()
                    await writer.wait_closed()
                except Exception:
                    pass
                logger.info("disconnect %s channel=%s", peer_s, channel)

        return _on_connect

    async def serve_forever(self) -> None:
        if not self._servers:
            await self.start()
        await asyncio.gather(*(s.serve_forever() for s in self._servers))

    async def stop(self) -> None:
        for session in list(self._sessions):
            await session.close()
        for server in self._servers:
            server.close()
            await server.wait_closed()
        self._servers.clear()

    def endpoints(self) -> dict[str, Any]:
        return {
            "host": self.host,
            "primary": {t.name.lower(): p for t, p in self.ports.items()},
            "ej": {t.name.lower(): p for t, p in self.ej_ports.items() if p is not None},
        }
