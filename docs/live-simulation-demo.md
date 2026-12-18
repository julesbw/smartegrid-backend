# SmartEGrid repeatable live demonstration

The supported entry point is `scripts/run_demo.sh`, run from any directory.
It resolves defaults from the backend repository, restores an isolated
`.demo/live-demo.db` from the immutable six-day template, and starts the
backend, dashboard, and seventh-day replay when requested.

The launcher never resets the normal development database. It only replaces
the database named by `DEMO_DB`, which must remain inside `DEMO_RUNTIME_DIR`.
Runtime databases, logs, PID files, and the optional broker data directory
are ignored under `.demo/`.

## One-time setup

Clone both repositories as siblings. The default frontend discovery checks the
nested dashboard layout first and then the direct sibling layout:

```bash
git clone https://github.com/julesbw/smartegrid-backend.git
git clone https://github.com/julesbw/smartegrid-dashboard.git ../smartegrid-dashboard
cd smartegrid-backend

uv venv --python 3.14.8 .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
cd ../smartegrid-dashboard
npm install
cd ../smartegrid-backend
```

The launcher uses `.venv/bin/python`. If it is absent, it stops with these
same setup commands; it does not install dependencies automatically. If the
frontend is elsewhere, set `DEMO_FRONTEND_ROOT` for that invocation. Relative
paths are resolved from the backend repository, not from the current shell
directory.

Mosquitto is started automatically in a dedicated Docker container when the
configured port is not already reachable. If Docker is unavailable, start a
local broker yourself on the configured port or use an existing compatible
broker. The launcher never stops or removes unrelated containers.

## Template

`data/demo_template.db` is the immutable six-day preload: 5,760 validated
readings, 10 meters, and 576 readings per meter for
`2026-01-01T00:00:00 <= timestamp < 2026-01-07T00:00:00`. The source
measurement interval is 900 seconds. The source CSV has no publisher instant,
so `scripts/create_demo_template.py` assigns deterministic UTC
`published_at` values while keeping measurement timestamps naive and copying
the source telemetry values.

If the template or checksum is missing, recreate it from the committed source
files. Existing templates are protected from accidental overwrite:

```bash
.venv/bin/python scripts/create_demo_template.py
```

Use `--force` only when intentionally regenerating a selected template path;
never point it at `.demo/live-demo.db`.

## Commands

Run all commands from the backend repository root, or invoke the script by its
path from another directory:

```bash
# Prepare six days, restart the isolated backend, and do not replay day seven.
./scripts/run_demo.sh reset

# Prepare six days and start the seventh-day replay.
./scripts/run_demo.sh start

# Restore six days and start a fresh replay again.
./scripts/run_demo.sh restart

# Stop only processes started by this launcher; preserve the database and broker.
./scripts/run_demo.sh stop

# Show paths, process IDs, database shape, and service readiness.
./scripts/run_demo.sh status
```

The `start`, `restart`, and `reset` commands intentionally replace the
isolated working database. They first stop a simulator or backend recorded by
the launcher and verify command, port, and repository ownership before doing
so. An unrecognized process on the configured backend port blocks the reset.

`reset` and backend restarts cause the existing backend-mode dashboard to
reconnect to the new WebSocket session and reload the fresh persisted snapshot.
If the frontend is already reachable, the launcher reuses it and does not
stop an unowned browser development server.

## Defaults and overrides

| Variable | Default | Meaning |
| --- | --- | --- |
| `DEMO_RUNTIME_DIR` | `.demo` | Isolated runtime directory |
| `DEMO_DB` | `.demo/live-demo.db` | Working database; must stay in the runtime directory |
| `DEMO_MQTT_HOST` / `DEMO_MQTT_PORT` | `127.0.0.1` / `1888` | Broker endpoint |
| `DEMO_MQTT_CONTAINER` | `smartegrid-demo-mqtt` | Dedicated container name if Docker is needed |
| `DEMO_BACKEND_HOST` / `DEMO_BACKEND_PORT` | `127.0.0.1` / `18006` | FastAPI endpoint |
| `DEMO_FRONTEND_HOST` / `DEMO_FRONTEND_PORT` | `127.0.0.1` / `5176` | Vite endpoint |
| `DEMO_FRONTEND_ROOT` | discovered sibling | Dashboard repository override |
| `DEMO_PUBLISH_INTERVAL` | `5` | Wall-clock seconds between simulator cycles |
| `DEMO_START_REPLAY` | `1` | Set to `0` only to prepare without replay |

The source measurement interval remains 900 seconds. Publishing cadence is a
wall-clock demo control and does not alter measurement timestamps or database
semantics. The replay window is the half-open day-seven interval:
`2026-01-07T00:00:00 <= timestamp < 2026-01-08T00:00:00`.

## Presentation sequence

Before the presentation, prepare the clean baseline and leave replay stopped:

```bash
./scripts/run_demo.sh reset
./scripts/run_demo.sh status
```

Open the dashboard and verify the ten meters and six-day historical charts.
When ready, start the live phase:

```bash
./scripts/run_demo.sh start
```

The seventh-day window has 96 cycles and publishes ten meters per cycle. A
five-second cadence takes about eight minutes. A shorter cadence is useful for
verification, but the presentation default is intentionally paced.

Useful logs are `.demo/demo-backend.log`, `.demo/demo-simulator.log`, and
`.demo/demo-frontend.log`. Do not commit `.demo/` contents, generated
databases, logs, PID files, or broker data.
