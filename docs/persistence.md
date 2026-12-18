# Database persistence

The API uses SQLite by default and also supports PostgreSQL through
`postgresql+asyncpg`. The configured URL is read from `DATABASE_URL`; the local
default is `sqlite+aiosqlite:///./data/smartegrid_runtime.db`.

Apply the current schema before starting the API:

```bash
alembic upgrade head
```

The API checks that Alembic has installed a revision and stops with an
instruction to migrate if the database is empty or unavailable. It never calls
`create_all` and never runs migrations itself. Use a disposable database when
testing a downgrade:

```bash
DATABASE_URL=sqlite+aiosqlite:////tmp/smartegrid-test.db alembic upgrade head
DATABASE_URL=sqlite+aiosqlite:////tmp/smartegrid-test.db alembic downgrade base
```

## Current schema

`meters` stores the complete metadata columns from
`data/building_metadata.csv`: meter, building, site and building type, floor
area, year and floor count, solar and battery flags, and optional name.
`telemetry_readings` stores every validated `TelemetryReading` field plus a
backend-generated ingestion instant. `(meter_id, timestamp)` is unique, and a
composite foreign key ensures each reading's building belongs to its meter.
Nonnegative fields, power factor range, interval positivity, schema version,
and finite floating point values have database checks.

The CSV metadata import runs during application startup. New rows are inserted;
exact existing matches are skipped; differing metadata for the same meter ID
raises an error and stops startup. The historical telemetry CSV is not loaded
by the application.

Measurement timestamps remain naive because the dataset timezone is not
confirmed. Publisher timestamps and server ingestion timestamps are aware UTC
instants. SQLite stores those instants as UTC-naive values internally and the
repository restores the UTC timezone on reads; PostgreSQL uses `TIMESTAMP WITH
TIME ZONE`. The original 900 or 3600 second measurement interval is stored
unchanged.

Each repository operation creates and closes its own `AsyncSession`. Writes use
explicit transactions. Telemetry insertion uses a targeted database conflict
clause for `(meter_id, timestamp)`: that conflict returns `False`, while other
integrity failures propagate. The MQTT consumer publishes its WebSocket event
after the repository transaction commits. The Paho callback schedules that
database write asynchronously; its MQTT QoS acknowledgement represents broker
delivery and can precede the database commit. A database failure is logged and
does not result in an application-level success event, but the MQTT publisher
does not receive a commit acknowledgement. MQTT processing is not exactly-once,
and process-local WebSocket delivery is not replayed after disconnection.

## Future schema changes

Add future tables or columns in a new revision under `migrations/versions/`,
then run and review `alembic upgrade head` on a disposable database. Analytical
results, tariffs, alerts, recommendations, reports, and users are intentionally
not part of this initial schema. They can be added in later migrations without
changing the raw telemetry table's meaning.
