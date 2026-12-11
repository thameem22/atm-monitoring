from __future__ import annotations

import argparse
import json
import logging

from atm_client.agent import AtmAgent
from atm_client.config import ClientConfig
from atm_client.runner.scenarios import run_scenario
from atm_monitoring.types import parse_atm_type


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Sync TCP ATM client for the monitoring server")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--atm-id", required=True)
    p.add_argument(
        "--type",
        required=True,
        help="dispenser | withdrawal_dispenser | desktop",
    )
    p.add_argument("--port", type=int, default=None)
    p.add_argument("--ej-port", type=int, default=None)
    p.add_argument("--slots", type=int, default=None)
    p.add_argument(
        "--scenario",
        default="default",
        choices=(
            "default",
            "heartbeat_storm",
            "ej_burst",
            "log_rotate",
            "admin_cycle",
            "fraud_escalation",
            "cash_flow",
        ),
    )
    p.add_argument("--background", action="store_true", help="Start HB/status threads")
    p.add_argument("-v", "--verbose", action="store_true")
    return p


def main() -> None:
    args = build_parser().parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    atm_type = parse_atm_type(args.type)
    slots = args.slots
    if slots is None:
        slots = 2 if atm_type.name == "DISPENSER" else 4
    cfg = ClientConfig(
        atm_id=args.atm_id,
        atm_type=atm_type,
        host=args.host,
        port=args.port,
        ej_port=args.ej_port,
        cassette_slots=slots,
    )
    agent = AtmAgent(cfg)
    agent.start(background=args.background)
    try:
        result = run_scenario(agent, args.scenario)
        print(json.dumps(result, indent=2, default=str))
    finally:
        agent.stop()


if __name__ == "__main__":
    main()
