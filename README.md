# SmartEGrid Backend

SmartEGrid is an academic smart-meter backend and simulator. The simulator
replays the included seven-day dataset through MQTT. The backend validates and
persists raw readings, provides REST and live WebSocket telemetry, and runs
bounded Business Logic and optional AI analysis on demand.

## Status

- **Implemented:** SQLite/PostgreSQL persistence, Alembic migrations, MQTT
  ingestion, REST telemetry and summary routes, `telemetry.updated` WebSocket
  events, typed on-demand analysis, Business Logic and AI Engine adapters,
  internal CSV/PDF report generation.
- **Verified environment:** Python 3.14.8. Other Python versions have not been
  release-acceptance tested.
- **Unavailable by default:** cost and carbon outputs remain null because no
  verified tariff schedule, tariff timezone, export compensation policy, or
  meter-to-region carbon-factor context is configured. Analysis does not
  infer these values.
- **Deferred:** authentication and authorization, report download/job
  endpoints, notification delivery, durable analytical-result storage, and
  distributed workers. Keep this prototype on a private development network.

## Architecture

```mermaid
flowchart LR
  CSV[Reference telemetry CSV] --> SIM[Simulator]
  SIM -->|MQTT QoS 1| MQTT[Mosquitto]
  MQTT --> CB[Validate and enqueue callback work]
  CB --> TS[Telemetry service]
  TS --> DB[(SQLite or PostgreSQL repositories)]
  TS -->|after commit| WS[WebSocket manager]

  REST[REST API] --> DB
  REST --> AS[On-demand AnalysisService]
  AS --> BL[Business Logic adapter]
  AS --> AI[Optional AI Engine adapter]
  AS --> RESP[Typed analysis response]
```

Synchronous analytical calculations run outside MQTT callbacks. The current
application uses one FastAPI worker because MQTT consumption and WebSocket
fan-out are process-local. MQTT QoS acknowledgement confirms broker delivery;
it is not a database commit acknowledgement.

## Requirements and installation

Install Git, [uv](https://docs.astral.sh/uv/), and Python 3.14.8. Docker Engine
with the Compose plugin is needed for the bundled Mosquitto setup; SQLite can
be used without PostgreSQL.

```bash
git clone https://github.com/julesbw/smartegrid-backend.git
cd smartegrid-backend
uv venv --python 3.14.8 .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
source .venv/bin/activate
```

PowerShell equivalent for environment creation and installation:

```powershell
git clone https://github.com/julesbw/smartegrid-backend.git
Set-Location smartegrid-backend
uv venv --python 3.14.8 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements-dev.txt
.\.venv\Scripts\Activate.ps1
```

`requirements-dev.txt` includes the pinned runtime requirements and the pinned
`httpx` test client. Tests use Python's built-in `unittest`; no external test
runner is needed. The included reference files are `data/energy_readings_7d.csv`
and `data/building_metadata.csv`.

## Start locally

From the repository root, copy the example environment file once. The
application reads environment variables from the process; it does not
automatically load `.env`.

macOS/Linux:

```bash
source .venv/bin/activate
cp -n .env.example .env
set -a
source .env
set +a
docker compose up -d mosquitto
alembic upgrade head
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

PowerShell (the committed example uses the default SQLite URL):

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
$env:DATABASE_URL = "sqlite+aiosqlite:///./data/smartegrid_runtime.db"
.\.venv\Scripts\Activate.ps1
docker compose up -d mosquitto
alembic upgrade head
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

In another terminal, with the virtual environment active, start the simulator:

```bash
python -m simulator.main
```

The default publish cadence is five seconds per dataset cycle. The complete
dataset contains 6,720 readings (672 readings for each of 10 meters), so a
default full replay takes about 56 minutes before processing overhead. For a
paced acceptance replay, use `PUBLISH_INTERVAL=0.05` on macOS/Linux or
`$env:PUBLISH_INTERVAL="0.05"` in PowerShell before starting the simulator.
See the [quickstart](docs/quickstart.md) for all terminals, migrations, REST,
WebSocket, and database options.

## Repeatable live demo

For a self-contained local presentation, clone the dashboard beside the
backend repository. The launcher discovers that sibling automatically, uses
the backend's `.venv`, and keeps its working database, logs, and PID files in
the ignored `.demo/` directory.

```bash
git clone https://github.com/julesbw/smartegrid-backend.git
git clone https://github.com/julesbw/smartegrid-dashboard.git ../smartegrid-dashboard
cd smartegrid-dashboard
npm install
cd ../smartegrid-backend
uv venv --python 3.14.8 .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
./scripts/run_demo.sh reset
```

`reset` restores six validated days and starts the backend without replay.
Use `./scripts/run_demo.sh start` when the presentation is ready to publish
day seven. The default cycle cadence is five seconds; override it for a test
run with `DEMO_PUBLISH_INTERVAL=0.05 ./scripts/run_demo.sh start`. The default
local URLs are the dashboard at `http://127.0.0.1:5176/` and API docs at
`http://127.0.0.1:18006/docs`.

```bash
./scripts/run_demo.sh status
./scripts/run_demo.sh restart
./scripts/run_demo.sh stop
```

The launcher starts or reuses a dedicated Mosquitto broker when Docker is
available. If the dashboard dependencies are not installed, run `npm install`
(or `npm ci`) in the dashboard repository. If `data/demo_template.db` is
missing, recreate it from the committed CSV and metadata with:

```bash
.venv/bin/python scripts/create_demo_template.py
```

The builder applies the current Alembic schema, validates all source fields,
and writes the immutable 5,760-reading template plus its checksum atomically.
It refuses to overwrite an existing template unless `--force` is supplied.
The launcher never resets databases outside `.demo/` (or an explicitly
configured `DEMO_RUNTIME_DIR`).

## API and analysis

- `GET /health`
- `GET /api/v1/meters`, `GET /api/v1/meters/{meter_id}`
- `GET /api/v1/meters/latest`
- `GET /api/v1/readings`
- `GET /api/v1/summary`
- `POST /api/v1/analysis`
- `GET /ws/live` (WebSocket upgrade)

OpenAPI and interactive docs are available from the running app at
`/openapi.json` and `/docs`. The checked-in HTTP artifact is
[`contracts/openapi.json`](contracts/openapi.json). The analysis request
requires explicit distinct meter IDs and a naive, half-open `[start, end)`
range, supports at most 10 meters and 10,000 readings across the request, and
returns typed Business Logic results with optional retrospective or live
causal AI analysis. Oversized requests fail with HTTP 413 rather than being
truncated. Analysis is read-only. Full request/response examples, statuses,
coverage, units, and errors are in the [analysis API guide](docs/analysis-api.md).

## Database options

SQLite is the default. Apply migrations before the first backend startup;
runtime startup checks the migrated schema and does not create tables. For
optional local PostgreSQL, start `docker compose --profile postgres up -d
postgres`, export the PostgreSQL `DATABASE_URL` shown in
[quickstart](docs/quickstart.md), and run `alembic upgrade head`. Compose
credentials are development-only. Do not remove Compose volumes to reset a
database that may contain user data.

## Tests and verification

```bash
python -m unittest discover -s tests -v
python -m compileall -q app simulator tests migrations
docker compose config --quiet
```

The [acceptance guide](docs/acceptance-testing.md) gives isolated SQLite and
MQTT replay procedures, persistence/restart checks, API scenarios, optional
PostgreSQL checks, and explicit result classifications. The [demo guide](docs/demo-guide.md)
is a shorter operator sequence.

## Metric and interval semantics

For the committed dataset, the arithmetic mean of recorded per-reading
`power_w` is approximately **1017.671158 W**. The backend's authoritative
summary average is energy-and-interval derived:
`sum(energy_kwh) * 3,600,000 / sum(interval_seconds)`, approximately
**1017.671202 W** for the same observations. Their small difference comes from
source value precision and the distinct calculations. Neither value is
simultaneous aggregate site power: one sums each meter's observed duration,
while instantaneous site demand would require meter readings aligned to the
same moment and summed across meters.

Keep these intervals distinct:

- **Measurement duration:** telemetry `interval_seconds`, copied from the
  source record; never inferred from timestamp spacing.
- **Analysis aggregation interval:** requested output window, reported as
  `analysis_interval_seconds` (with analytical metadata
  `measurement_interval_seconds` describing source interval coverage).
- **Simulator cadence:** `PUBLISH_INTERVAL`, wall-clock delay between MQTT
  cycles.
- **Frontend refresh cadence:** client-controlled network/UI polling or
  rendering frequency; it does not change source measurement duration.

Historical measurement timestamps are naive because the source timezone has
not been established. Do not label or convert them to UTC without verified
source context.

## Documentation

- [Quickstart](docs/quickstart.md)
- [Demonstration sequence](docs/demo-guide.md)
- [Acceptance testing](docs/acceptance-testing.md)
- [Known limitations](docs/known-limitations.md)
- [Analysis API contract and examples](docs/analysis-api.md)
- [Persistence model](docs/persistence.md)
- [Frontend integration](docs/frontend-integration.md)
- [Frontend analytics contract](docs/frontend-analytics-integration.md)
