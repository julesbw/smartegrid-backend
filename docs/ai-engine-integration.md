# AI Engine integration

This integration selectively ports the rules/statistics engine from
`smartegrid-data` commit
`4e7114d39af83a48b77720e5a79856630d1e9d87` into
`app/analytics/ai/`. The source branch had no newer commits when fetched.

The standalone AI API, database API, dashboard, data generator, and database
files were not ported. The integration does not modify the Phase 1 contracts,
backend runtime, persistence layer, requirements files, or public endpoints.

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

Stable result IDs and deterministic AI alert IDs are retained in internal
`AIExecution` and `AIAlertRecord` structures. The existing Phase 1 public types
do not expose those identifiers; adding them is a future contract decision.
AI alerts are mapped with an `ai_` prefix and remain distinct from Business
Logic `threshold_` alerts.

## Future runtime integration

The consolidation branch will need to:

1. Retrieve complete raw telemetry through the persistence repository port.
2. Select `RETROSPECTIVE_BATCH` or `LIVE_CAUSAL` explicitly.
3. Supply a complete time range and hourly `AggregationSpec`.
4. Decide how internal evidence and stable IDs should become public, if at all.
5. Persist or publish derived results only through a future runtime service.

No AI results are persisted or exposed through REST/WebSocket routes in this
phase.
