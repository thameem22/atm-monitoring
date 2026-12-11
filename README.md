# atm-monitoring

Asyncio TCP **ATM monitoring server** with typed ATMs and matching clients.

Each ATM type uses a **different TCP port** (and optional EJ side channel). ATMs dial in, register, heartbeat, report cash ops / alerts, and (where supported) upload electronic journal chunks. The server tracks online state, cassette levels, and events in memory.

## ATM types

| Type | Primary port | EJ port | Notes |
|------|--------------|---------|-------|
| `dispenser` | 9101 | — | Cash-out only; no card withdraw |
| `withdrawal_dispenser` | 9102 | 9202 | Withdraw auth + dispense + EJ |
| `desktop` | 9103 | 9203 | Teller/desktop; alerts + EJ |

## Protocol

Length-prefixed binary frames: `[u32 length][u8 type][body…]`.

Messages include login/heartbeat/logout, dispense, withdraw, status, alert, and chunked EJ upload.

## Quick start

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
pip install -e ".[ ]"  # or: pip install -r requirements-dev.txt && pip install -e .
pip install -r requirements-dev.txt
pip install -e .
```

Start the monitor:

```bash
python -m atm_monitoring.server --verbose
# or: atm-monitor -v
```

Connect a client:

```bash
python -m atm_monitoring.client --atm-id DSP-01 --type dispenser --action demo
python -m atm_monitoring.client --atm-id WD-01 --type withdrawal_dispenser --action demo
python -m atm_monitoring.client --atm-id DT-01 --type desktop --action demo
```

One-shot in-process demo:

```bash
python examples/run_demo.py
```

## Tests

```bash
pytest -q
```

## Layout

```
atm_monitoring/
  protocol/     # framed codec + messages
  server/       # multi-port MonitorServer + sessions
  client/       # AtmClient TCP simulator
  state/        # in-memory monitor registry
```

## License

MIT
