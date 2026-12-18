# Quickstart

This guide starts the local SQLite-backed API and dataset simulator from a
clean checkout. Python 3.14.8 is the verified environment for this release
readiness pass. Other versions are not claimed as verified.

## Prerequisites and install

Install Git, uv, Python 3.14.8, and Docker Engine with Docker Compose. From a
terminal:

~~~bash
git clone https://github.com/julesbw/smartegrid-backend.git
cd smartegrid-backend
uv venv --python 3.14.8 .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
~~~

PowerShell uses `.venv/Scripts/python.exe` for the `uv pip --python` argument.
Activate the environment before running the remaining commands:

~~~bash
source .venv/bin/activate
~~~

~~~powershell
.\.venv\Scripts\Activate.ps1
~~~

The development file includes the pinned runtime requirements and `httpx`,
the only third-party test-only dependency. Tests run with the Python standard
library `unittest` module.

## Configure and migrate

SQLite is the default and needs no database server. Copy `.env.example` once;
the file documents settings, but `app.core.config` reads process environment
variables and does not load `.env` automatically.

~~~bash
cp -n .env.example .env
set -a
source .env
set +a
docker compose up -d mosquitto
alembic upgrade head
~~~

PowerShell with the example SQLite database:

~~~powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
$env:DATABASE_URL = "sqlite+aiosqlite:///./data/smartegrid_runtime.db"
docker compose up -d mosquitto
alembic upgrade head
~~~

Do not delete `data/smartegrid_runtime.db` to reset a database unless you have
confirmed it contains no user data. For tests, prefer a temporary database.

## Start the backend and simulator

Activate `.venv` in each new terminal. Terminal 1, repository root:

~~~bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
~~~

Wait for the MQTT consumer startup log. Startup also verifies the Alembic
schema and inserts missing meter metadata from `data/building_metadata.csv`.
Terminal 2:

~~~bash
python -m simulator.main
~~~

The simulator publishes 672 chronological readings per meter, one reading
from each of the 10 meters per cycle. The default 5-second publishing cadence
replays the dataset in about 56 minutes. To accelerate a full local demo, set
`PUBLISH_INTERVAL=0.05` before starting the simulator (for PowerShell,
`$env:PUBLISH_INTERVAL="0.05"`). The publishing cadence does not alter the
900-second measurement interval in these rows.

## Check REST and WebSocket

Terminal 3:

~~~bash
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8000/api/v1/meters
curl http://127.0.0.1:8000/api/v1/meters/latest
curl 'http://127.0.0.1:8000/api/v1/readings?meter_id=M001&start=2026-01-01T00%3A00%3A00&end=2026-01-02T00%3A00%3A00&limit=1000&offset=0'
~~~

Connect a diagnostic WebSocket client with:

~~~bash
python scripts/test_websocket.py
~~~

Its URL is `ws://127.0.0.1:8000/ws/live`. Events use the existing
`telemetry.updated` envelope. A new WebSocket has no backlog; recover history
through REST. Telemetry `interval_seconds` is the persisted source measurement
duration.

## Request an analysis

The endpoint is read-only. Meter IDs are mandatory, unique, and must exist.
The range is naive and half-open `[start, end)`. This example requests one
meter for one day with optional retrospective AI analysis:

~~~bash
curl -sS -X POST http://127.0.0.1:8000/api/v1/analysis \
  -H 'content-type: application/json' \
  -d '{
    "meter_ids": ["M001"],
    "start": "2026-01-01T00:00:00",
    "end": "2026-01-02T00:00:00",
    "aggregation_interval_seconds": 3600,
    "incomplete_window_policy": "exclude",
    "analysis_mode": "business_logic",
    "ai_analysis_mode": "retrospective_batch"
  }'
~~~

For live-causal AI, change `ai_analysis_mode` to `live_causal`. Both AI modes
require a 3600-second aggregation interval. Missing tariff/carbon context
produces null financial and emissions values with explicit statuses. A
request above 10,000 matching readings returns HTTP 413 in full; it is never
silently truncated. Full error and response examples are in
[analysis-api.md](analysis-api.md).

## Optional PostgreSQL

Start the optional Compose database:

~~~bash
docker compose --profile postgres up -d postgres
export DATABASE_URL='postgresql+asyncpg://smartegrid:smartegrid-dev-only@localhost:5432/smartegrid'
alembic upgrade head
~~~

Then start the API in that same environment. Compose credentials are for local
development only. Do not remove Compose volumes to reset a database that may
contain user data.

## Tests and shutdown

~~~bash
python -m unittest discover -s tests -v
docker compose down
~~~

`docker compose down` stops the bundled services and preserves named volumes.
Use the [acceptance guide](acceptance-testing.md) to verify persistence,
restart behavior, duplicate replay prevention, and the complete 6,720-reading
flow in an isolated environment.
