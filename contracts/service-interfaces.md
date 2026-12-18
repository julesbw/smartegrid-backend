# SmartEGrid internal service interfaces

Status: current backend service contract after persistence, Business Logic,
and AI Engine integration. These interfaces preserve the Phase 1 raw telemetry
boundary. Analytical result persistence remains out of scope.

## Responsibilities and data flow

The backend has four distinct data layers:

1. **Raw MQTT payload**: untrusted bytes received on
   `smartegrid/meters/{meter_id}/telemetry`.
2. **Validated telemetry**: the existing `TelemetryReading` Pydantic model in
   `app/schemas/telemetry.py`. It is the complete source record retained by
   the repository.
3. **Frontend reading**: the `ProcessedReading` projection in
   `app/schemas/processed_reading.py`. It exposes the persisted measurement
   interval additively through REST and WebSocket responses.
4. **Derived analysis**: on-demand results produced from persisted telemetry
   by `AnalysisService` and exposed through `POST /api/v1/analysis`. Derived
   values are not written into the validated telemetry record.

The current ingestion path is:

```text
MQTT bytes
  -> Pydantic validation and topic/meter check
  -> meter ownership/building validation
  -> atomic repository save
  -> ProcessedReading projection
  -> telemetry.updated WebSocket event
```

Historical and latest REST responses read retained validated records and
apply the same frontend projection. Analytical processing reads a bounded
persisted snapshot, groups by meter, applies an explicit aggregation policy,
and invokes the adapter. It is not performed in the MQTT callback.

## Repository contracts

The protocols are defined beside their implementations:

- `app.repositories.meter_repository.MeterRepository`
- `app.repositories.telemetry_repository.TelemetryRepository`

### Meter metadata

`MeterRepository` provides:

- `get_all() -> list[Meter]`
- `get_by_id(meter_id) -> Meter | None`

The runtime uses `SQLAlchemyMeterRepository` backed by the migrated meter
metadata table. It preserves the protocol's return types and returns `None`
for an unknown meter.

### Raw telemetry persistence and queries

`TelemetryRepository` provides:

- `save(reading: TelemetryReading) -> bool`
- `exists(meter_id, timestamp) -> bool`
- `get_latest(meter_id) -> TelemetryReading | None`
- `get_all_latest() -> list[TelemetryReading]`
- `get_readings(meter_id, start, end, limit, offset)`
- `count(meter_id, start, end) -> int`
- `get_all_readings(meter_id, start, end)`

`save` is the authoritative duplicate-prevention operation. It must atomically
insert the `(meter_id, timestamp)` key and return `False` when that key already
exists. Callers must not implement a check-then-save sequence using `exists`.
The active SQLAlchemy implementation uses the composite database uniqueness
constraint and an atomic conflict-ignore insert.

`exists` is available for diagnostics and read-side decisions only. It is not
a consistency mechanism.

Historical filters use a half-open interval: `start <= timestamp < end`.
Historical results are ordered deterministically by timestamp and then meter ID.
Latest readings are selected by maximum measurement timestamp per meter,
including when records arrive out of order.

The repository stores the complete validated `TelemetryReading`, including
measurement interval, occupancy, temperature, battery values, grid import and
export, and publication timestamp. No analytical field is backfilled with a
zero merely because it is unavailable.

## Telemetry semantics

`TelemetryReading` is reused as the single validated internal telemetry model;
no second raw or validated telemetry model is introduced. The raw MQTT bytes
remain untrusted until `TelemetryReading.model_validate_json` succeeds.

The existing route paths and WebSocket event envelope remain unchanged. The
frontend reading projection has an additive measurement field:

- REST response models continue to use `ProcessedReading`.
- WebSocket events continue to use the `telemetry.updated` envelope with
  version `1.0`.
- `ProcessedReading.interval_seconds` is copied from the validated persisted
  `TelemetryReading`; it is never inferred from timestamp spacing.
- `tariff_band`, estimated cost, grid emissions, anomaly, and anomaly-type
  fields in this telemetry projection remain null. Analysis is returned by
  its separate typed endpoint.

The projection deliberately does not expose every raw field. This is a
presentation decision; it does not mean those fields are discarded from the
repository.

## Interval semantics

Three independent intervals are used:

### Measurement interval

`TelemetryReading.interval_seconds` describes the source observation represented
by that reading. The current standard values are:

- `900` seconds: 15-minute measurement.
- `3600` seconds: 60-minute measurement.

The simulator now derives its measurement interval from source timestamps (or
validates a declared source interval). It rejects a configured interval that
does not match the data. Therefore, changing metadata cannot relabel a
15-minute CSV as hourly data.

### Simulator publishing cadence

`simulator.main.SIMULATOR_PUBLISH_INTERVAL_SECONDS` controls the wall-clock
delay between MQTT publication cycles. Its current default is five seconds.
It controls message cadence only and must never be copied into
`TelemetryReading.interval_seconds`.

### Analytical aggregation interval

`app.contracts.intervals.AggregationSpec` describes the requested output
window. It is independent of both source measurement and simulator cadence.
The contract supports 900-second and 3600-second targets and carries an
explicit `IncompleteWindowPolicy`:

- `EXCLUDE` is the default. A window is emitted only when the required source
  coverage is complete.
- `INCLUDE_PARTIAL` permits a partial window and the adapter must preserve the
  fact that coverage was incomplete.

Aggregation rules:

- Energy quantities are summed in kWh.
- When interval energy represents the full source interval, time-weighted
  average power is calculated as
  `sum(energy_kwh) * 3,600,000 / sum(interval_seconds)` watts.
- Peak power is the maximum observed `power_w` reading in the selected window.
  It is not described as an instantaneous physical peak.
- Readings are grouped independently by meter. One meter must not contribute
  to another meter's window.
- A 3600-second window built from 900-second readings requires four complete
  source readings under the default policy.
- There is no universal aggregation rule for occupancy, battery state of
  charge, temperature, or other contextual fields. An adapter must define
  field-specific behavior before exposing an aggregate.

The summary service reports observed aggregates. The analysis service applies
the requested analytical resampling outside the MQTT callback.

## Analytical adapter boundaries

The minimal typed ports are in `app.contracts.analytics`:

- `BusinessLogicPort`
- `AIEnginePort`
- `AnalyticsRequest`
- typed Business Logic and AI result dataclasses

`AnalyticsRequest` carries the existing `TelemetryReading` objects, a list of
meter IDs, a time range, an `AggregationSpec`, and the AI engine's existing
`flexible_load_kwh` input. It supports multiple meters at the boundary while
keeping source readings grouped by meter.

### Business Logic adapter

The current `origin/feature/business-logic` implementation contains separate
energy, cost, carbon, validation, variance, and alert functions. The Phase 1
port represents the implemented energy, cost, carbon, and alert summaries per
meter. Tariff and carbon results are optional because the current validated
MQTT model does not carry tariff rates or emission factors.

The active adapter maps persisted readings and explicit tariff/carbon context
to the Business Logic calculations. The runtime has no default tariff or
carbon provider and does not invent rates, timezone, export compensation, or
emission factors.

### AI Engine adapter

The current `origin/feature/ai-engine` implementation accepts one meter's
hour-aligned rows with `timestamp`, `energy_kwh`, and boolean `occupied` fields.
It returns a success envelope containing a summary, hourly profile, daily
trends, consumption trends, load-shifting output, recommendations, and
alerts. These are represented by the typed AI result classes.

The implemented adapter:

- groups a multi-meter request per meter;
- maps occupancy to `occupied=True` if any contributing source interval is
  occupied, avoiding a false unoccupied-wastage result for partially occupied
  hourly windows;
- aggregates only complete 900-second source windows into 3600-second inputs,
  and accepts 3600-second source records directly;
- preserves the persisted measurement interval metadata;
- rejects unsupported or mixed source intervals and missing occupancy as an
  unavailable AI context; and
- runs the synchronous/pandas-heavy engine in a worker thread.

`AnalysisService` connects both adapters to bounded persistent repository
queries. `POST /api/v1/analysis` exposes optional typed AI summaries, profiles,
trends, findings, recommendations, load-shifting results, and AI alerts.
`retrospective_batch` and `live_causal` are explicit, separate modes. Business
Logic threshold alerts remain separate from AI anomalies and alerts. No AI
results are written to the telemetry repository or emitted over WebSocket.

## Timestamp policy

The current backend accepts and stores naive measurement timestamps. The MQTT
consumer rejects timezone-aware measurement timestamps, and REST historical
filters reject timezone-aware values. This behavior is retained for
compatibility and is not a UTC contract.

The simulator currently emits an aware UTC `published_at` while its source
measurement timestamp is naive. These two fields must not be treated as if
they shared an established timezone.

No timezone is silently assigned to historical measurements. The proposed
migration is:

1. Establish the source timezone and DST policy for every dataset and meter.
2. Version the telemetry contract with an explicit timezone policy.
3. Backfill or reject ambiguous historical rows under that policy.
4. Normalize new persisted timestamps to UTC while retaining source-timezone
   provenance where required.
5. Update repository filtering, indexes, OpenAPI examples, simulator data,
   and frontend display rules together.

## Errors and idempotency

- Invalid MQTT payloads are rejected by Pydantic and are not persisted.
- Topic/payload meter mismatches are rejected.
- Unknown meters and building mismatches fail before persistence.
- Duplicate `(meter_id, timestamp)` records return no processed event.
- Repository range and pagination violations raise validation errors.
- Analytics adapters must return typed errors or failed results without
  changing raw telemetry already persisted.

The current MQTT path is idempotent at the repository write boundary. A
duplicate lookup must never be used as a substitute for atomic persistence.

## Outstanding domain decisions

The following domain policies remain unspecified or fixed only as prototype
behavior:

- whether costs use total energy or grid import as the billable quantity;
- tariff band boundaries, timezone, taxes, currency, export compensation, and
  whether dataset tariffs override configured tariffs;
- static, dynamic, or reference carbon-factor precedence and treatment of
  exported energy;
- occupancy aggregation semantics;
- battery charge/discharge and state-of-charge aggregation semantics;
- Public configurability of AI anomaly thresholds, severity vocabulary, and
  durable AI alert lifecycle;
- recommendation persistence and acknowledgement behavior; and
- the authoritative timezone policy for historical data.

## Compatibility and scope limits

The additive `POST /api/v1/analysis` contract and `interval_seconds` telemetry
projection are documented in the checked-in OpenAPI artifact. Existing REST
paths, required response fields, WebSocket event envelope, and raw telemetry
semantics remain intact. Analytical results are not persisted. Report
downloads, notification delivery, authentication, and authorization are not
implemented. AI recommendations are available only in the typed analysis
response; there are no standalone recommendation endpoints.
