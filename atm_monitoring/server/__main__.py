from __future__ import annotations

import argparse
import json
import logging
import signal
import threading
import time

from atm_monitoring.server.monitor import MonitorServer
from atm_monitoring.types import DEFAULT_EJ_PORTS, DEFAULT_PORTS, AtmType, parse_atm_type


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="ATM monitoring server (sync multi-port TCP via socketserver)"
    )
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


def _status_loop(server: MonitorServer, interval: float, stop: threading.Event) -> None:
    while not stop.wait(interval):
        snap = server.registry.snapshot_all()
        print(
            json.dumps(
                {
                    "ts": time.time(),
                    "online": len(server.registry.list_online()),
                    "atms": snap,
                    "fraud_cases": len(server.registry.fraud_cases()),
                },
                indent=2,
            )
        )


def main() -> None:
    args = build_parser().parse_args()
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
    server.start()
    print(json.dumps({"endpoints": server.endpoints()}, indent=2))

    stop = threading.Event()

    def _on_signal(*_args: object) -> None:
        stop.set()

    signal.signal(signal.SIGINT, _on_signal)
    signal.signal(signal.SIGTERM, _on_signal)

    dump_thread: threading.Thread | None = None
    if args.dump_status_every > 0:
        dump_thread = threading.Thread(
            target=_status_loop,
            args=(server, args.dump_status_every, stop),
            daemon=True,
            name="status-dumper",
        )
        dump_thread.start()

    try:
        while not stop.wait(0.5):
            pass
    finally:
        server.stop()


if __name__ == "__main__":
    main()
