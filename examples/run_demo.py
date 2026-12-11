"""Spin up the monitor and three typed ATM clients briefly."""

from __future__ import annotations

import asyncio
import json

from atm_monitoring.client.atm_client import AtmClient
from atm_monitoring.server.monitor import MonitorServer
from atm_monitoring.types import AtmType


async def main() -> None:
    server = MonitorServer(host="127.0.0.1")
    await server.start()
    serve = asyncio.create_task(server.serve_forever())
    print(json.dumps(server.endpoints(), indent=2))

    clients = [
        AtmClient(atm_id="DSP-01", atm_type=AtmType.DISPENSER, cassette_slots=2),
        AtmClient(atm_id="WD-01", atm_type=AtmType.WITHDRAWAL_DISPENSER),
        AtmClient(atm_id="DT-01", atm_type=AtmType.DESKTOP),
    ]
    try:
        for c in clients:
            await c.connect()
            await c.login()
            await c.heartbeat()
            print(json.dumps({"login": c.info()}))
        await clients[0].dispense((2, 0))
        await clients[1].withdraw(6000)
        await clients[1].upload_ej(b"wd journal\n")
        await clients[2].alert(9, "paper low")
        await clients[2].upload_ej(b"desktop journal\n")
        print(json.dumps({"monitor": server.registry.snapshot_all()}, indent=2))
    finally:
        for c in clients:
            try:
                await c.logout()
            except Exception:
                pass
            await c.close()
        serve.cancel()
        await server.stop()


if __name__ == "__main__":
    asyncio.run(main())
