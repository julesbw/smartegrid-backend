# Known limitations

This file distinguishes implemented behavior from unavailable or deferred
release scope. It describes the academic prototype; it is not a production
security or availability claim.

## Implemented

- Raw validated telemetry is persisted through async SQLite or PostgreSQL
  repositories after Alembic migration. Duplicate `(meter_id, timestamp)`
  rows are ignored atomically.
- REST telemetry/history and the existing `telemetry.updated` WebSocket event
  expose the stored `interval_seconds` additively.
- `POST /api/v1/analysis` performs bounded, read-only on-demand Business Logic
  analysis with optional typed AI Engine analysis. Analytical work is outside
  MQTT callbacks.
- Analysis requires explicit selection of 1–10 known distinct meters and a
  naive, valid `[start, end)` range. It accepts no more than 10,000 selected
  readings and returns HTTP 413 for a larger request rather than truncating.
- SQLite and PostgreSQL analysis reads use a bounded database snapshot.
  SQLite uses a read transaction; PostgreSQL uses `REPEATABLE READ`.

## Unavailable without verified context

- Runtime tariff schedule and tariff timezone.
- Export compensation rate or policy.
- Carbon factors and meter-to-region mapping.
- Therefore, cost and emissions results are null by default and remain null
  when provider coverage is incomplete. They are not zero and are not
  extrapolated from partial context.
- Historical measurement timezone. `timestamp`, `start`, and `end` remain
  naive; the backend does not assign UTC or local time.
- The bundled CSV includes precomputed tariff, cost, emissions, and anomaly
  label columns, but the simulator does not send those as telemetry context
  and analysis does not silently reuse them. The backend checkout contains no
  verified `tariff_schedule.csv` or `carbon_emission_factors.csv`; explicit
  provider interfaces remain available for verified caller-supplied context.

## Operational limits

- One FastAPI worker is required for the current process-local MQTT consumer
  and WebSocket manager. There is no cross-worker coordination.
- MQTT QoS acknowledgement can happen before the asynchronous database write
  commits. It is not proof of durable persistence, and end-to-end MQTT delivery
  is not exactly-once.
- WebSocket events are not replayed or stored. Each client has a queue bounded
  at 256 events and a 10-second send timeout; a slow client can be closed with
  code 1013. Recover latest state/history through REST after reconnecting.
- `GET /api/v1/readings` uses bounded offset pagination with pages up to 1,000
  rows. Pages do not share a snapshot, expose no total/completeness flag, and
  can shift during concurrent inserts or backfills. Clients should deduplicate
  by `(meter_id, timestamp)`.
- Analysis rejects requests above 10,000 source readings and returns one
  unpaginated result. SQLite/PostgreSQL use one bounded snapshot. A custom
  repository fallback checks page counts, but cannot detect every
  same-count replacement; its consistency guarantee is weaker.
- The publisher's QoS confirmation is broker-level. The API does not expose a
  per-publish database-commit receipt.

## Analytics and product scope

- Business Logic threshold alerts are separate from AI anomalies and AI
  alerts. They do not populate telemetry anomaly fields or
  `EnergySummary.anomaly_count`.
- AI analysis is deterministic rule/statistics-based academic prototype logic,
  not a trained forecasting model or a guarantee of actionable advice.
- `live_causal` processes observations in chronological causal mode; it is
  not a streaming inference service or notification channel.
- CSV/PDF report generation exists as an internal on-demand service method.
  There is no report HTTP download endpoint, durable report job, or guaranteed
  artifact retention. The local `generated_reports/` directory is ignored by
  Git and existing files are user data.
- Alerts are analysis results, not a durable lifecycle or delivery system.
  Notification delivery is unavailable.
- Authentication and authorization are not implemented. The bundled broker
  allows anonymous access and is bound to loopback by Compose. Keep the
  application on a private development network; do not expose it publicly.
- No frontend browser or deployment acceptance is claimed by this backend
  documentation pass.

## Data and metric interpretation

The included 15-minute source records have naive historical timestamps. Their
`interval_seconds` is the measurement duration, independent of simulator MQTT
publish cadence, requested analysis aggregation interval, and frontend
refresh frequency. Aggregated `measurement_interval_seconds` is metadata
about persisted observation durations, not a replacement for the source
telemetry field.

For the committed dataset, arithmetic mean `power_w` is approximately
1017.671158 W, while the backend's energy-and-interval-derived summary average
is approximately 1017.671202 W. The latter is the existing summary calculation
and remains authoritative. Neither is simultaneous site power: combined site
demand requires readings aligned to the same instant across meters.
