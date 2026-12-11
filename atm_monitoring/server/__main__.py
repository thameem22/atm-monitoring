from __future__ import annotations

import argparse
import asyncio
import json
import logging
import signal

from atm_monitoring.server.monitor import MonitorServer
from atm_monitoring.types import DEFAULT_EJ_PORTS, DEFAULT_PORTS, AtmType, parse_atm_type


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="ATM monitoring server (multi-port TCP)")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument(
        "--port",
        action="append",
        default=[],
        metavar="TYPE=PORT",
        help="Override primary port, e.g. dispenser=9101 (repeatable)",
    )
    p.add_argument(
        "--ej-port",
        action="append",
        default=[],
        metavar="TYPE=PORT",
        help="Override EJ port, e.g. desktop=9203 (repeatable)",
    )
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("--dump-status-every", type=float, default=0.0, help="Seconds; 0=off")
    return p


def _parse_port_overrides(items: list[str]) -> dict[AtmType, int]:
    out: dict[AtmType, int] = {}
    for item in items:
        if "=" not in item:
            raise SystemExit(f"expected TYPE=PORT, got {item!r}")
        name, port_s = item.split("=", 1)
        out[parse_atm_type(name)] = int(port_s)
    return out


async def _status_loop(server: MonitorServer, interval: float) -> None:
    while True:
        await asyncio.sleep(interval)
        snap = server.registry.snapshot_all()
        print(json.dumps({"online": len(server.registry.list_online()), "atms": snap}, indent=2))


async def _run(args: argparse.Namespace) -> None:
    ports = dict(DEFAULT_PORTS)
    ports.update(_parse_port_overrides(args.port))
    ej_ports: dict[AtmType, int | None] = dict(DEFAULT_EJ_PORTS)
    for t, p in _parse_port_overrides(args.ej_port).items():
        ej_ports[t] = p

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    server = MonitorServer(host=args.host, ports=ports, ej_ports=ej_ports)
    await server.start()
    print(json.dumps({"endpoints": server.endpoints()}, indent=2))

    stop = asyncio.Event()

    def _signal(*_args: object) -> None:
        stop.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _signal)
        except NotImplementedError:
            # Windows
            signal.signal(sig, lambda *_: stop.set())

    tasks: list[asyncio.Task] = [asyncio.create_task(server.serve_forever())]
    if args.dump_status_every > 0:
        tasks.append(asyncio.create_task(_status_loop(server, args.dump_status_every)))

    await stop.wait()
    for t in tasks:
        t.cancel()
    await server.stop()


def main() -> None:
    args = build_parser().parse_args()
    try:
        asyncio.run(_run(args))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
