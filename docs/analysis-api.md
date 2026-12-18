# On-demand analytical API

## Runtime behavior

`POST /api/v1/analysis` runs the existing Business Logic adapter against a
bounded snapshot of persisted raw telemetry. The operation reads telemetry
without updating it. Cost and carbon values come only from explicit context
providers; missing or incomplete provider coverage makes the whole affected
per-meter result `null`. Dataset fields such as estimated cost, emissions, and
anomaly labels are not used as analytical inputs.

Business Logic threshold alerts are returned in `alerts`. They are not AI
anomalies, and the response has no anomaly field. AI Engine integration is not
part of this runtime.

## Request

The body is an `AnalysisRequest`:

~~~json
{
  "meter_ids": ["M001", "M002"],
  "start": "2026-01-01T00:00:00",
  "end": "2026-01-02T00:00:00",
  "aggregation_interval_seconds": 3600,
  "incomplete_window_policy": "include_partial"
}
~~~

| Field | Type | Rules |
| --- | --- | --- |
| `meter_ids` | string array | Required; 1–10 known, unique, non-empty meter IDs |
| `start` | naive ISO 8601 datetime | Required; inclusive lower boundary |
| `end` | naive ISO 8601 datetime | Required; exclusive upper boundary, later than `start` |
| `aggregation_interval_seconds` | positive integer | Required analytical window size in seconds |
| `incomplete_window_policy` | `exclude` or `include_partial` | Required; controls incomplete output windows |

Timezone-aware timestamps are rejected with HTTP 422. The API does not infer a
timezone for these historical source timestamps. Aggregation windows are
aligned to the adapter's fixed naive epoch. A source observation that crosses
the requested end or a target window boundary is rejected rather than split
or prorated.

The query uses `[start, end)` and selects only the requested meters. The
request-wide reading limit is 10,000 rows, across every selected meter. A
request over that limit is rejected in full; no readings are silently
truncated. Repository reads use stable `(timestamp, meter_id)` ordering and
bounded pages of at most 1,000 rows. The SQLAlchemy SQLite path reads within a
single explicit transaction snapshot, and PostgreSQL uses `REPEATABLE READ`.
Fallback repositories use bounded offset pages with before/after counts and
return HTTP 409 if the count changes. Those fallback count checks cannot detect
a concurrent same-count replacement. The configured SQLite and PostgreSQL
repositories use the single-snapshot query instead. SQLite snapshot behavior
depends on the configured database journal/locking behavior; PostgreSQL
snapshots do not include later commits. The analysis result is an on-demand
view, not a durable snapshot.

## Response

The success response is an `AnalysisResponse` with one `MeterAnalysisResponse`
per requested meter. Counts are readings, not aggregation windows:

- `source_reading_count`: matched persisted readings before window policy.
- `analyzed_reading_count`: readings included in emitted aggregation windows.
- `energy`: energy values in kWh. `total_energy_kwh` and the component energy
  fields are sums over analyzed readings. `net_grid_energy_kwh` is grid import
  less grid export.
- `cost`: `null` unless all required tariff and export context exists for all
  analyzed readings. Its energy fields are kWh and monetary fields are EUR.
  `total_cost_eur` is gross grid import cost; `export_revenue_eur` is export
  compensation; `net_cost_eur` is import cost less export revenue.
- `carbon`: `null` unless all analyzed readings have explicit carbon context.
  Emissions are kg or tonnes CO2e; the factor is kg CO2e/kWh.
- `alerts`: Business Logic threshold alerts. It is an empty array when no
  thresholds are configured. This phase configures no thresholds at startup.

The source and analyzed counts make excluded incomplete windows visible. Cost
and carbon are set to `null` when the selected aggregation excludes any source
readings, so partial known values are not represented as full-range totals.
With `include_partial`, totals cover all stored source observations in the
range; they do not estimate energy or context for gaps between observations.

## Errors

| Status | Meaning | Response `detail` |
| --- | --- | --- |
| 404 | Unknown meter or no matching readings | String message |
| 409 | Repository fallback detects a changed result count during pagination | `{"code":"analysis_snapshot_changed","message":"..."}` |
| 413 | Request-wide limit exceeded | `{"code":"analysis_reading_limit_exceeded","message":"...","max_readings":10000,"requested_readings":N}` |
| 422 | Invalid meter selection/range, aware timestamps, or unsupported aggregation | FastAPI validation issue list or a domain error string |

The endpoint does not change `TelemetryRecord` rows. The existing MQTT path
continues to persist telemetry and publish the existing WebSocket event
envelope independently of analytical requests.

## Context datasets and provider policy

The original `smartegrid-data` reference directory contains
`reference_data/tariff_schedule.csv` and
`reference_data/carbon_emission_factors_7d.csv`. The tariff rows identify
themselves as synthetic assumptions and do not establish a timezone or an
export compensation policy. The carbon file has a simulated region and
synthetic factor label, without a verified meter-to-region mapping. These
files are therefore not loaded as application defaults. The default tariff
and carbon providers are `None`, which keeps those results unavailable.

`TariffProvider` and `CarbonProvider` interfaces and explicit mapping/dataframe
providers are available for a caller with verified context. No fallback rate,
timezone, export rate, or carbon factor is invented. Context must cover every
included source reading; partial provider coverage yields a null whole result.

## Reports and lifecycle

`AnalysisService.generate_report()` keeps the existing CSV/PDF report
generation available on demand. It loads the same bounded meter/time scope and
runs synchronous report work off the event loop. MQTT ingestion does not call
the analysis or report service. There are no report routes, durable report
jobs, persisted alert state, or notification delivery in this phase.
CSV reports may show a known per-reading import cost while leaving export
revenue and net cost blank when exported energy has no explicit compensation
rate. The PDF period summary leaves the full cost result unavailable when
required context is incomplete.

## OpenAPI

The generated REST schema is `contracts/openapi.json`. Regenerate it from the
runtime application after API changes:

~~~bash
.venv/bin/python -c \
  'import json; from app.main import app; print(json.dumps(app.openapi(), indent=2, sort_keys=True))' \
  > contracts/openapi.json
~~~

WebSocket routes are not part of OpenAPI; their existing envelope and event
contract remain documented in `contracts/websocket.md`.
