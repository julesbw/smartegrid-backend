# Acceptance testing

This guide records how to verify the checked-in backend without touching
existing databases, Docker volumes, or `generated_reports/`. Classify every
check as **passed**, **failed**, **blocked**, or **unexecuted**. Do not call a
blocked or unexecuted check passed. Run commands from the repository root.

## Environment and clean install

Verified target for this release pass: Python 3.14.8. Start from a clean
checkout/worktree, create an isolated environment, and install both requirement
sets through the development include:

~~~bash
uv venv --python 3.14.8 .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/python --version
uv pip check --python .venv/bin/python
~~~

`requirements-dev.txt` includes pinned `requirements.txt` and `httpx==0.29.0`.
The suite uses standard-library `unittest`, so no test-runner package is
needed. Verify the complete suite and compilation:

~~~bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m compileall -q app simulator tests migrations
git diff --check
~~~

The migration tests exercise isolated temporary SQLite files. For an explicit
empty SQLite migration/API smoke check, set a unique temporary `DATABASE_URL`,
run migrations, start the app, and verify health and meter metadata. Never use
the existing local runtime database for destructive testing.

## Full replay and transport acceptance

Use an isolated database and MQTT broker. A dedicated Mosquitto container or
an otherwise unused loopback port avoids disturbing any existing broker or
named volumes. If the standard Compose broker is used, do not remove its
volume. Set `DATABASE_URL`, `MQTT_HOST`, and `MQTT_PORT` before migration and
API startup, and use one Uvicorn worker.

1. Apply `alembic upgrade head` to a new SQLite database.
2. Start the backend and open a WebSocket listener at `/ws/live` that counts
   valid `telemetry.updated` data entries.
3. Replay the complete dataset using
   `PUBLISH_INTERVAL=0.05 .venv/bin/python -m simulator.main`; record
   wall-clock elapsed time and calculate `6,720 / elapsed_seconds` readings
   per second.
4. Verify the simulator completes 672 cycles, REST/database reads show 6,720
   persisted records (672 per meter), and WebSocket delivery/counts are
   recorded independently.
5. Stop and restart only the backend using the same database. Verify readings
   remain available through REST and analysis.
6. Reconnect WebSocket and replay the unchanged dataset. Verify row counts
   remain constant and duplicate readings emit no second telemetry event.
7. Record any WebSocket close 1013, application exceptions, DB errors, replay
   lag, or mismatch among publication, WebSocket, and persisted counts.

MQTT QoS 1 acknowledgements confirm delivery to the broker; they can precede
database commit. A successful replay requires independent persisted-count
verification. WebSocket delivery is also process-local and not durable.

## API, analytical and frontend contracts

With an isolated persistent SQLite database containing the dataset, verify:

- Health and meter endpoints, `GET /api/v1/meters/latest`, bounded historical
  `GET /api/v1/readings`, and `GET /api/v1/summary` retain their existing
  response fields.
- WebSocket `/ws/live` still uses the version `1.0` event envelope and
  `telemetry.updated` event. `interval_seconds` equals the persisted source
  field; it is not inferred from timestamp spacing.
- A valid one-meter and multi-meter analysis returns explicit range, analysis
  mode/interval, per-meter status and coverage, stable IDs, units, Business
  Logic results, and optional AI output. Raw telemetry counts and values do
  not change.
- Business Logic cost/carbon values stay null when context is missing or
  incomplete. No partial contextual total is presented as complete.
- Retrospective and live-causal AI modes return the corresponding typed
  result families and preserve separate Business Logic threshold alerts and
  AI findings/alerts.
- A known meter with no readings reports an empty result; insufficient
  history, incomplete coverage, unavailable context, and an actual empty
  range are distinguishable in statuses.
- Unknown meters return 404. Duplicate meter IDs, empty/reversed or
  timezone-aware ranges, unsupported aggregation, and malformed bodies return
  validation errors. The request requires 1–10 distinct meters and a valid
  half-open `[start, end)` range.
- More than 10,000 readings across the entire request returns HTTP 413 and an
  `analysis_reading_limit_exceeded` detail with `max_readings` and
  `requested_readings`; it is not truncated.
- REST reading pagination is deterministic by timestamp then meter ID,
  bounded at 1,000 rows per page, and offset based. Pages have no shared
  snapshot or total/completeness flag. Deduplicate by `(meter_id, timestamp)`;
  concurrent inserts/backfills can shift pages.
- Analysis uses a bounded database snapshot for SQLite/PostgreSQL. A custom
  fallback repository uses bounded pages and count checks; a detected count
  change returns 409, but same-count changes may not be detected.

The exact analysis contract and complete JSON examples live in
[analysis-api.md](analysis-api.md). The OpenAPI artifact must match the runtime
application generated by:

~~~bash
.venv/bin/python -c 'import json; from app.main import app; print(json.dumps(app.openapi(), indent=2, sort_keys=True))' > contracts/openapi.json
~~~

WebSocket is not represented in OpenAPI. Frontend compatibility also requires
naive timestamps to remain unzoned and microsecond precision to be preserved
for adjacent exclusive boundaries.

## PostgreSQL integration

If Docker is available, use a fresh, disposable PostgreSQL instance and
database with no existing volume or user data. Run:

~~~bash
DATABASE_URL='postgresql+asyncpg://USER:PASSWORD@127.0.0.1:PORT/DB' .venv/bin/alembic upgrade head
DATABASE_URL='postgresql+asyncpg://USER:PASSWORD@127.0.0.1:PORT/DB' .venv/bin/alembic check
~~~

Then verify meter metadata initialization, ingestion, duplicate uniqueness,
bounded analysis, process restart, and raw-row persistence against that
database. If a disposable isolated server cannot be made available, mark
PostgreSQL integration **unverified**. Do not modify or clean an existing
PostgreSQL volume.

## Result record

For each run, record commit, OS, Python version, database dialect, broker
configuration, test command, count/result, elapsed time, and log evidence.
Report these independently:

| Check | Result to record |
| --- | --- |
| Unit/integration regression suite | Passed/failed and exact test count |
| Clean install and `pip check` | Passed/failed/blocked and versions |
| SQLite migration and persistence | Passed/failed and isolated DB method |
| PostgreSQL migration/persistence | Passed/failed/blocked/unexecuted |
| Full MQTT replay | elapsed seconds, readings/sec, cycle and row counts |
| WebSocket delivery | event count, disconnects/overflow, reconnect behavior |
| Restart and duplicate replay | pre/post counts and duplicate events |
| Analysis/API/frontend contracts | endpoint cases and response/error checks |
| Docker transport | exact test setup; otherwise unverified |

The current acceptance run's specific results belong in the release report, not
in a generic document as if every environment had reproduced them.
