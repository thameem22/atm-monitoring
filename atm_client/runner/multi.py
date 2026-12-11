"""Spawn multiple sync ATM clients (threads or processes)."""

from __future__ import annotations

import argparse
import json
import logging
import multiprocessing as mp
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from atm_client.agent import AtmAgent
from atm_client.config import ClientConfig
from atm_client.runner.scenarios import run_scenario
from atm_monitoring.types import AtmType, parse_atm_type

logger = logging.getLogger(__name__)


def build_configs(
    *,
    count: int,
    atm_type: str,
    host: str,
    prefix: str = "ATM",
) -> list[ClientConfig]:
    configs: list[ClientConfig] = []
    types_cycle = [
        AtmType.DISPENSER,
        AtmType.WITHDRAWAL_DISPENSER,
        AtmType.DESKTOP,
    ]
    for i in range(count):
        if atm_type == "mixed":
            t = types_cycle[i % len(types_cycle)]
        else:
            t = parse_atm_type(atm_type)
        slots = 2 if t == AtmType.DISPENSER else 4
        configs.append(
            ClientConfig(
                atm_id=f"{prefix}-{i+1:03d}",
                atm_type=t,
                host=host,
                cassette_slots=slots,
            )
        )
    return configs


def run_one(config: ClientConfig, scenario: str) -> dict[str, Any]:
    agent = AtmAgent(config)
    try:
        agent.start()
        result = run_scenario(agent, scenario)
        return {"ok": True, "atm_id": config.atm_id, "result": result}
    except Exception as exc:
        logger.exception("client %s failed", config.atm_id)
        return {"ok": False, "atm_id": config.atm_id, "error": str(exc)}
    finally:
        agent.stop()


def run_threaded(
    configs: list[ClientConfig],
    *,
    scenario: str = "default",
    max_workers: int | None = None,
) -> list[dict[str, Any]]:
    workers = max_workers or min(32, max(1, len(configs)))
    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(run_one, cfg, scenario): cfg for cfg in configs}
        for fut in as_completed(futs):
            results.append(fut.result())
    return results


def _process_entry(payload: tuple[dict, str]) -> dict[str, Any]:
    cfg_dict, scenario = payload
    cfg = ClientConfig(
        atm_id=cfg_dict["atm_id"],
        atm_type=cfg_dict["atm_type"],
        host=cfg_dict["host"],
        port=cfg_dict.get("port"),
        ej_port=cfg_dict.get("ej_port"),
        cassette_slots=cfg_dict.get("cassette_slots", 4),
    )
    return run_one(cfg, scenario)


def run_processes(
    configs: list[ClientConfig],
    *,
    scenario: str = "default",
) -> list[dict[str, Any]]:
    payloads = [(c.to_dict(), scenario) for c in configs]
    with mp.Pool(processes=min(len(configs), mp.cpu_count() or 2)) as pool:
        return list(pool.map(_process_entry, payloads))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Run multiple sync ATM clients")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--count", type=int, default=3)
    p.add_argument(
        "--type",
        default="mixed",
        help="dispenser | withdrawal_dispenser | desktop | mixed",
    )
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
    p.add_argument("--mode", choices=("thread", "process"), default="thread")
    p.add_argument("--prefix", default="ATM")
    p.add_argument("-v", "--verbose", action="store_true")
    return p


def main() -> None:
    args = build_parser().parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    configs = build_configs(
        count=args.count, atm_type=args.type, host=args.host, prefix=args.prefix
    )
    t0 = time.time()
    if args.mode == "process":
        results = run_processes(configs, scenario=args.scenario)
    else:
        results = run_threaded(configs, scenario=args.scenario)
    elapsed = time.time() - t0
    ok = sum(1 for r in results if r.get("ok"))
    print(
        json.dumps(
            {"ok": ok, "total": len(results), "elapsed_sec": elapsed, "results": results},
            indent=2,
            default=str,
        )
    )


if __name__ == "__main__":
    main()
