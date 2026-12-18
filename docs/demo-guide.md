# Demo guide

This demonstration uses the committed 6,720-row dataset and an isolated local
SQLite database if the `DATABASE_URL` override below is used. It is designed
for a second team member on macOS/Linux with Python 3.14.8, uv, and Docker
Compose. Run commands from the repository root. Start a fresh temporary
database only; preserve any existing runtime database and generated reports.
Activate `.venv` in each terminal used below.

## 1. Install and start infrastructure

~~~bash
uv venv --python 3.14.8 .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
docker compose up -d mosquitto
~~~

For a demo-only isolated SQLite file, export a unique path and run migrations:

~~~bash
export DATABASE_URL="sqlite+aiosqlite:////tmp/smartegrid-demo-$(date +%s).db"
alembic upgrade head
~~~

The temporary file is outside the project. Keep its path available for any
later restart of the backend.

## 2. Start the backend and initialize meters

~~~bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
~~~

At startup the application checks the migrated schema, loads the 10 meter
metadata rows from `data/building_metadata.csv`, and connects the MQTT
consumer. Verify from a second terminal:

~~~bash
curl -sS http://127.0.0.1:8000/health
curl -sS http://127.0.0.1:8000/api/v1/meters
~~~

Expected: health status `ok`; meter count `10` with IDs `M001` through
`M010`.

## 3. Observe live telemetry ingestion

Start a WebSocket diagnostic client in a third terminal, then start the
simulator in another:

~~~bash
python scripts/test_websocket.py
~~~

~~~bash
PUBLISH_INTERVAL=0.05 python -m simulator.main
~~~

The simulator reports 672 cycles and 6,720 publication attempts when complete.
Each cycle sends one reading for each of the ten meters. Confirm persisted
records independently of MQTT acknowledgements:

~~~bash
curl -sS 'http://127.0.0.1:8000/api/v1/readings?meter_id=M001&limit=1000&offset=0'
curl -sS http://127.0.0.1:8000/api/v1/meters/latest
~~~

Each `/readings` page contains at most 1,000 records. For the full timeline,
request later offsets or use a bounded analysis request. `GET /meters/latest`
should contain one latest record per meter after complete replay. Events should
use `type: telemetry.updated`, version `1.0`, and include the source
`interval_seconds` value of 900.

## 4. Retrieve historical data and run Business Logic

Example one-meter one-day REST history request:

~~~bash
curl -sS 'http://127.0.0.1:8000/api/v1/readings?meter_id=M001&start=2026-01-01T00%3A00%3A00&end=2026-01-02T00%3A00%3A00&limit=1000&offset=0'
~~~

Example read-only Business Logic analysis for two meters and a complete day:

~~~bash
curl -sS -X POST http://127.0.0.1:8000/api/v1/analysis \
  -H 'content-type: application/json' \
  -d '{
    "meter_ids": ["M001", "M006"],
    "start": "2026-01-01T00:00:00",
    "end": "2026-01-02T00:00:00",
    "aggregation_interval_seconds": 3600,
    "incomplete_window_policy": "exclude",
    "analysis_mode": "business_logic"
  }'
~~~

The response identifies the analysis range, interval, per-meter coverage and
units. Cost and carbon values remain null by default because verified
providers are not configured. Threshold alerts, if any, are Business Logic
alerts; they are not AI anomalies.

## 5. Run both AI modes

For retrospective hourly profiles, findings, wastage summaries,
recommendations, and associated AI alerts:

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

For chronological causal anomaly and spike analysis, use the same request and
set `ai_analysis_mode` to `live_causal`. AI requires hourly aggregation. The
dataset contains historical simulated measurements; `live_causal` means the
AI adapter evaluates those observations causally in time order. It does not
mean that the endpoint is a live-streaming predictor. Inspect `ai_status`,
coverage, finding IDs, and meter associations. AI alerts remain nested in
`ai_analysis`; threshold alerts remain in the separate `alerts` array.

## 6. Restart and confirm persistence

Stop only the backend with Ctrl+C. Start it again with the same exported
`DATABASE_URL`:

~~~bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
~~~

Verify `/api/v1/meters/latest`, `/api/v1/readings`, and `/api/v1/analysis`
still return the stored data. WebSocket connections are process-local and
must reconnect; events missed during downtime are not replayed.

## 7. Replay duplicates

Stop and restart the simulator with the same dataset and meter/timestamp
identities:

~~~bash
PUBLISH_INTERVAL=0.05 python -m simulator.main
~~~

The final stored row count should remain 6,720, with 672 readings for each
meter. Duplicate readings should not generate duplicate `telemetry.updated`
events. Check database-backed REST results after the simulator exits; MQTT QoS
1 publication acknowledgement alone is not proof of persistence.

## Troubleshooting

- **Backend exits before serving:** verify migrations used the same
  `DATABASE_URL` exported for Uvicorn, then inspect the error and run
  `alembic upgrade head` against the intended database.
- **MQTT connection refused:** run `docker compose ps`; ensure Mosquitto is
  listening on `127.0.0.1:1883`, and check `MQTT_HOST`/`MQTT_PORT`.
- **No meters:** confirm `data/building_metadata.csv` exists and startup
  completed without conflicting metadata.
- **No live event after restart:** reconnect the WebSocket and query REST for
  latest state; there is no event replay.
- **WebSocket closes with 1013:** a slow client exceeded its bounded queue or
  send timeout. Reconnect and recover from REST. This does not identify a
  database write failure.
- **Cost or emissions show null:** no verified context providers are
  configured by default. Do not replace null with zero.
- **An analysis request returns 413:** reduce the time range or meter set;
  the endpoint rejects over 10,000 selected source readings without
  truncation.
- **Replay timing differs:** 0.05 seconds is a target sleep per simulator
  cycle; message processing, console output, and machine load add elapsed
  time. Record observed duration and stored counts.

The [acceptance guide](acceptance-testing.md) defines isolated verification
and how to classify checks that cannot run.
