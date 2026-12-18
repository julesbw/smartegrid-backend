# Business Logic integration layer

This document records the Business Logic implementation added on
`feature/analytics-integration` and its runtime integration on
`feature/backend-consolidation`. The reusable calculations were adapted from
Daniela's `origin/feature/business-logic` commit
`9cd2f981be34f8fad9f3fe886a017ca74601457c` without importing that branch's
backend infrastructure, dashboard, report worker, or public routes.

## Runtime boundary

The integration lives in `app/analytics/business/`:

```text
TelemetryReading objects
        |
        v
BusinessLogicAdapter.analyze()
        |
        +-- interval validation and aggregation
        +-- DataFrame conversion in a worker thread
        +-- explicit tariff/carbon providers
        +-- energy, cost, carbon, variance, and threshold calculations
        v
tuple[BusinessLogicResult, ...]
```

The adapter implements the Phase 1 `BusinessLogicPort` shape without changing
`app/contracts/analytics.py`. FastAPI startup injects it into the bounded
`AnalysisService`, which reads persistent telemetry for explicit meter/time
scopes and exposes `POST /api/v1/analysis`. The adapter remains outside the
MQTT consumer and WebSocket event path. See
[`analysis-api.md`](analysis-api.md) for runtime and API behavior.

The adapter uses `asyncio.to_thread` because the adapted calculations use
pandas synchronously. No pandas-heavy work is performed in MQTT callbacks.

## Source timestamp semantics

The current simulator replays rows at timestamps `00:00`, `00:15`, `00:30`,
and so on. The source energy values also correspond to the listed power over
the following 900 seconds; for example, `314.47 W * 900 / 3,600,000` is the
CSV value `0.07862 kWh` after rounding. The current operational interpretation
is therefore that a measurement timestamp is the **start** of its observation
interval:

```text
[timestamp, timestamp + interval_seconds)
```

The existing schema does not contain an explicit `timestamp_semantics` field,
so this is a verified simulator/dataset convention rather than a universal
historical guarantee. The aggregation layer makes the convention explicit and
rejects observations that cannot be assigned without allocation rules.

Naive measurement timestamps remain naive. The integration never calls pandas
with `utc=True`, never localizes them to UTC, and never assumes Europe/Paris.
Timezone-aware historical measurements are rejected until an explicit source
timezone policy exists.

## Aggregation semantics

`app/analytics/business/aggregation.py` provides deterministic, independent
per-meter windows.

- Source observations use half-open coverage intervals.
- Output windows are half-open: `[window_start, window_end)`.
- Window boundaries are aligned to a fixed naive `1970-01-01 00:00:00` epoch.
  This is arithmetic alignment only; it does not assign a timezone.
- A source observation must fit wholly inside one output window.
- An hourly observation is never distributed into four quarter-hour windows.
- A partially overlapping observation is rejected rather than prorated.
- Duplicate identities `(meter_id, timestamp)` are rejected.
- Overlapping source intervals are rejected.
- Gaps reduce coverage; readings are never imputed.
- `EXCLUDE` omits incomplete windows.
- `INCLUDE_PARTIAL` returns a window with `complete=False` and its actual
  `coverage_seconds`.
- Empty windows are not fabricated.
- Energy quantities are summed in kWh.
- Time-weighted average power is
  `sum(energy_kwh) * 3,600,000 / sum(covered_interval_seconds)`.
- `observed_peak_power_w` is the largest observed `power_w`; it is not claimed
  to be an instantaneous physical peak.
- Battery charge and discharge are additive energy quantities. Battery state
  of charge, occupancy, temperature, and other contextual fields have no
  universal aggregation rule and are not silently aggregated.

`AggregatedWindow` retains source keys, coverage, completeness, average power,
and observed peak internally. These are candidates for a future public
contract extension because the unchanged Phase 1 `BusinessLogicResult` does
not expose them.

## Tariffs and carbon

The integration requires explicit providers:

- `TariffProvider` returns a band, import rate, and optional export rate for an
  exact meter/timestamp observation.
- `CarbonProvider` returns either an explicit emission factor or explicit
  reference emissions.

Included providers are:

- `StaticTariffProvider`
- `MappingTariffProvider`
- `DataFrameTariffProvider`
- `StaticCarbonProvider`
- `MappingCarbonProvider`
- `DataFrameCarbonProvider`

No Daniela default tariff or `0.074` carbon factor is used implicitly. If
required context is absent, cost or carbon remains `None`. The cost result
distinguishes gross grid-import cost, theoretical consumption cost, export
revenue, and net electricity cost.

The bundled CSV contains precomputed tariff, cost, emissions, and anomaly
label columns, but the simulator only emits the telemetry fields in the
versioned MQTT schema. The analysis service does not silently import those
precomputed columns as provider context or AI labels.

## Alerts and reports

Threshold alerts are separate from AI anomalies. Alert IDs are deterministic
SHA-256 identities derived from meter, timestamp, and metric. The internal
alert structure records `notification_sent=False`; no notification mechanism
exists in this phase.

CSV and PDF generation is provided by `reports.py` and is reachable through
`AnalysisService.generate_report()` for an explicit on-demand request. It does
not create durable jobs, persist alert state, or register download endpoints.
PDF generation uses the direct `reportlab==5.1.3` dependency.

## Runtime integration

The current service:

1. Reads a complete, bounded raw `TelemetryReading` snapshot for selected
   meters and a half-open time range.
2. Applies the requested aggregation interval and incomplete-window policy.
3. Accepts explicit tariff/carbon providers; the runtime defaults to no
   provider until authoritative context is configured.
4. Runs Business Logic calculations through `asyncio.to_thread`.
5. Keeps derived results separate from raw telemetry persistence.
6. Exposes on-demand CSV/PDF generation through the same analysis service.

SQLAlchemy repositories and migrations provide persistent raw telemetry.
AI Engine integration is implemented as an optional adapter through the same
bounded analysis service; it remains separate from Business Logic threshold
alerts. Durable alert state, report-job storage, authentication, and report
download endpoints remain outside this phase. The typed HTTP request,
response, filters, limits, and error contracts are in
[`analysis-api.md`](analysis-api.md).
