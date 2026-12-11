from __future__ import annotations

import argparse
import asyncio
import json
import logging

from atm_monitoring.client.atm_client import AtmClient
from atm_monitoring.types import parse_atm_type


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="ATM TCP client for the monitoring server")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--atm-id", required=True)
    p.add_argument(
        "--type",
        required=True,
        help="dispenser | withdrawal_dispenser | desktop",
    )
    p.add_argument("--port", type=int, default=None, help="Override primary TCP port")
    p.add_argument("--ej-port", type=int, default=None, help="Override EJ TCP port")
    p.add_argument("--slots", type=int, default=4, choices=(2, 4))
    p.add_argument(
        "--action",
        default="demo",
        choices=("demo", "heartbeat", "status", "dispense", "withdraw", "alert", "ej"),
    )
    p.add_argument("--amount-cents", type=int, default=4000)
    p.add_argument("-v", "--verbose", action="store_true")
    return p


async def _run(args: argparse.Namespace) -> None:
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    atm_type = parse_atm_type(args.type)
    client = AtmClient(
        atm_id=args.atm_id,
        atm_type=atm_type,
        host=args.host,
        port=args.port,
        ej_port=args.ej_port,
        cassette_slots=args.slots,
    )
    await client.connect()
    try:
        ack = await client.login()
        print(json.dumps({"login": {"session_id": ack.session_id, "next_seq": ack.next_seq}}))
        if args.action in ("demo", "heartbeat"):
            hb = await client.heartbeat()
            print(json.dumps({"heartbeat": {"seq": hb.seq}}))
        if args.action in ("demo", "status"):
            st = await client.status()
            print(
                json.dumps(
                    {
                        "status": {
                            "atm_id": st.atm_id,
                            "online": st.online,
                            "cassette": list(st.cassette),
                        }
                    }
                )
            )
        if args.action in ("demo", "dispense") and atm_type.name != "DESKTOP":
            amounts = tuple([1] + [0] * (args.slots - 1))
            try:
                d = await client.dispense(amounts)
                print(json.dumps({"dispense": {"remaining": list(d.remaining)}}))
            except RuntimeError as exc:
                print(json.dumps({"dispense_error": str(exc)}))
        if args.action in ("demo", "withdraw") and atm_type.name != "DISPENSER":
            try:
                w = await client.withdraw(args.amount_cents)
                print(
                    json.dumps(
                        {
                            "withdraw": {
                                "auth_code": w.auth_code,
                                "plan": list(w.dispense_plan),
                            }
                        }
                    )
                )
            except RuntimeError as exc:
                print(json.dumps({"withdraw_error": str(exc)}))
        if args.action in ("demo", "alert"):
            a = await client.alert(1001, "cassette low")
            print(json.dumps({"alert_ack": {"seq": a.seq}}))
        if args.action in ("demo", "ej") and client.ej_port is not None:
            ej = await client.upload_ej(b"EJ line 1\nEJ line 2\n")
            print(json.dumps({"ej": {"upload_id": ej.upload_id, "status": ej.status}}))
        await client.logout()
    finally:
        await client.close()


def main() -> None:
    args = build_parser().parse_args()
    asyncio.run(_run(args))


if __name__ == "__main__":
    main()
