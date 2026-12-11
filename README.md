# atm-monitoring

**Synchronous** multi-port TCP ATM monitoring server plus a **separate** `atm_client` package.

Transport is blocking `socket` I/O on `socketserver.ThreadingTCPServer` (one thread per connection). Clients use the same framed binary protocol over sync TCP. Converting this stack to asyncio later is intentionally a library/architecture change — not a mechanical `async def` rename.

## Layout

```
atm_monitoring/          # server + shared protocol/net/state
  net/                   # FramedSocket (blocking)
  protocol/              # messages + codec
  server/                # socketserver monitor + handlers
  state/                 # thread-safe registry
atm_client/              # SEPARATE client package (run many processes)
  ops/                   # heartbeat, status, ej, logs, admin, fraud, cash
  local/                 # journal / log buffer / fraud heuristics
  runner/                # multi-client thread/process launcher
```

## ATM types / ports

| Type | Primary | EJ |
|------|---------|-----|
| `dispenser` | 9101 | — |
| `withdrawal_dispenser` | 9102 | 9202 |
| `desktop` | 9103 | 9203 |

## Client capabilities

- Heartbeat (with optional background thread)
- Status reporting + alerts
- EJ file upload (side channel)
- Diagnostic log file upload
- Admin ops (lock/unlock, reload cassette, mode, clear alerts, soft reboot)
- Fraud reporting (categories + severity → case / lock recommendation)
- Cash dispense / withdraw (type-gated)

## Quick start

```bash
pip install -e .
pip install -r requirements-dev.txt

# server
python -m atm_monitoring.server -v

# one client
python -m atm_client --atm-id DSP-01 --type dispenser --scenario default

# many clients (separate package / processes)
python -m atm_client.runner --count 6 --type mixed --mode thread --scenario default
```

## Tests

```bash
pytest -q
```

## License

MIT
