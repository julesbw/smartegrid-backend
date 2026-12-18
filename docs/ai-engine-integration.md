# AI Engine integration

This integration selectively ports the rules/statistics engine from
`smartegrid-data` commit
`4e7114d39af83a48b77720e5a79856630d1e9d87` into
`app/analytics/ai/`. The source branch had no newer commits when fetched.

The standalone AI API, database API, dashboard, data generator, and database
files were not ported. The AI rules engine is called by the persistent
analytical application service; derived AI output is computed on demand and is
not persisted. Existing Phase 1 contracts, persistence behavior, and
telemetry/WebSocket envelopes remain intact.

## Adapter boundary

`AIEngineAdapter` implements the existing `AIEnginePort` shape:

```text
TelemetryReading objects
        |
        v
per-meter hourly mapping
        |
        +-- complete 900-second windows -> 3600-second AI rows
        +-- complete 3600-second windows -> direct hourly AI rows
        +-- explicit occupancy and temperature mapping
        v
isolated rules/statistics engine in a worker thread
        |
        v
typed AIAnalysisResult per meter
```

The adapter executes each meter independently and uses `asyncio.to_thread` so
the pandas-based engine does not block the FastAPI event loop or MQTT callback.

## Interval and timestamp semantics

The AI Engine is explicitly hourly. Its request must use an
`AggregationSpec(3600)` analysis interval.

- 900-second source observations are aggregated through the existing Business
  Logic aggregation utility.
- Only complete hourly windows are passed to the AI Engine.
- 3600-second source observations are accepted directly as complete hourly
  observations; four source rows are not required.
- Missing hours remain missing. Rows are never compressed into synthetic
  consecutive observations.
- Source timestamps are treated as interval starts and remain naive.
- Timezone-aware historical timestamps are rejected until a source timezone
  policy exists.
- Observations that overlap, duplicate, cross a window boundary, or cannot be
  allocated without proration are rejected by the shared aggregation utility.

The conservative occupancy policy is `any occupied`: if any complete source
interval in an hourly window has `occupancy > 0`, the mapped AI row is
`occupied=True`. This avoids treating partially occupied hours as unoccupied
wastage. Missing occupancy context does not become `False`; the mapping
rejects that window/request explicitly. Temperature is mapped from `temperature_c` using an interval-weighted
mean when values are available. The current source engine does not use
temperature in a decision, but the mapped field is preserved.

## Ported algorithm behavior

The following source rules are preserved:

- Adaptive anomaly baseline using the prior same-hour/occupancy history,
  median, MAD, and the source threshold formula.
- Chronology-aware spikes requiring actual one-hour timestamp spacing, stable
  occupancy, and the source increase/doubling thresholds.
- Retrospective unoccupied wastage episodes requiring at least two consecutive
  anomalous hours.
- Retrospective peak classification from non-anomalous occupied hourly
  profiles with at least three observations per hour.
- Flexible-load shifting simulation.
- Rule-based recommendations and AI-specific alerts.

Dataset columns such as `anomaly` and `anomaly_type` are not used as inputs.
They are only present in isolated source evaluation fixtures.

## Batch versus live analysis

`AIAnalysisMode.RETROSPECTIVE_BATCH` preserves the full source behavior,
including historical peak profiles, wastage episodes, load-shifting scenarios,
and recommendations.

`AIAnalysisMode.LIVE_CAUSAL` runs only the chronological anomaly and spike
logic. It deliberately omits:

- Wastage episode grouping, which uses future rows to determine whether an
  incident lasts at least two hours.
- Peak-hour classification, which compares the complete historical profile.
- Load-shifting recommendations, which require that retrospective profile.
- Batch recommendations based on the complete result set.

The anomaly baseline itself is causal: each row is compared only with prior
same-hour/occupancy observations. Explicit tests verify that appending a future
observation does not alter earlier baselines or anomaly flags.

Batch profiles and load-shifting scenarios must not be presented as real-time
predictions. A future live service must select `LIVE_CAUSAL` and define a
separate policy for when enough history exists.

## Insufficient evidence and identities

When no complete hourly input exists, the adapter returns a typed result with:

- Empty consumption trends and hourly profile
- No alerts
- No load-shifting result
- An `Insufficient Data` recommendation
- Evidence retained internally that the result is insufficient

Unanalyzed observations are not marked normal. A `baseline=None` value remains
the indication that the source engine had insufficient prior history.

Stable result IDs and deterministic AI alert IDs are emitted by the analysis
API. Findings, trends, profiles, recommendations, load-shifting scenarios, and
alerts carry stable content identities and meter associations. AI alerts are
marked `alert_source: "ai_engine"` and remain distinct from Business Logic
threshold alerts marked `alert_source: "business_logic_threshold"`.

## Runtime and API integration

`AnalysisService` loads one bounded, persistent telemetry result set for both
Business Logic and optional AI processing. AI mode is selected with the
additive `ai_analysis_mode` field on `POST /api/v1/analysis`:

- `retrospective_batch` includes batch-only profiles, wastage episodes,
  load-shifting results, and recommendations.
- `live_causal` emits chronological anomaly and spike results and omits those
  retrospective operations.
- AI requires `aggregation_interval_seconds: 3600`; the selected source range
  remains half-open and uses persisted source interval metadata.
- Typed responses include AI status and coverage evidence. AI output can be
  present with `incomplete_coverage` when some complete hourly rows exist; its
  summary then describes those rows, not the complete requested range.
- An empty meter result is `empty`; missing/mixed/unsupported measurement
  context is `unavailable_context`; insufficient baseline history is reported
  separately. None of these states is treated as normal consumption.

AI execution runs in a worker thread. It is not called from MQTT ingestion and
does not modify raw telemetry or publish results over WebSocket. The API has no
authentication in the academic prototype and is not intended for public
exposure. Durable AI result storage, report downloads, and notification
delivery are not implemented.
