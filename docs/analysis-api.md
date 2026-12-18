# Analytical API and frontend integration contract

## Supported HTTP operations

| Endpoint | Purpose | Completeness behavior |
| --- | --- | --- |
| `GET /api/v1/summary` | Existing aggregate energy summary for one optional meter or all meters in a range. Cost and emissions are nullable; `anomaly_count` remains null. | Returns the bounded query result; cost/emissions remain null if context is missing or incomplete. |
| `POST /api/v1/analysis` | Typed, read-only Business Logic analysis for explicitly selected meters and a half-open range. | Returns per-meter status and coverage metadata. It never silently truncates input. |

There is no HTTP endpoint for report downloads, notification delivery, AI
anomalies, AI alerts, or recommendations. CSV/PDF report generation exists as
an on-demand internal service operation only. Threshold alerts in analysis
responses are Business Logic threshold outputs and must not be presented as AI
findings.

## Request

`POST /api/v1/analysis` requires explicit meter selection and a valid range:

~~~json
{
  "meter_ids": ["M001"],
  "start": "2026-01-01T00:00:00",
  "end": "2026-01-01T00:15:00",
  "aggregation_interval_seconds": 900,
  "incomplete_window_policy": "include_partial",
  "analysis_mode": "business_logic"
}
~~~

| Field | Type | Rules |
| --- | --- | --- |
| `meter_ids` | string array | Required; 1–10 distinct, non-empty, known IDs. |
| `start` | naive ISO 8601 datetime | Required; inclusive lower boundary. |
| `end` | naive ISO 8601 datetime | Required; exclusive upper boundary, later than `start`. |
| `aggregation_interval_seconds` | positive integer | Required target Business Logic window size in seconds. |
| `incomplete_window_policy` | `exclude` or `include_partial` | Required; controls whether incomplete aligned windows contribute energy results. |
| `analysis_mode` | `business_logic` | Optional; defaults to the only implemented mode. Other values are rejected. |

Time filters accept up to microsecond precision, matching Python datetime and
the persisted timestamp precision. The range is always `[start, end)`. For
adjacent rolling windows, use the previous end as the next start; do not
subtract a millisecond or microsecond. A timestamp exactly equal to `end` is
excluded. Offset-bearing or `Z` timestamps are rejected because no verified
timezone for these historical source measurements is available. The response
preserves naive timestamps; clients must not label them UTC or local time.

Analysis windows align to a fixed naive epoch. A source observation is selected
by its persisted start timestamp and its persisted `interval_seconds`. It must
fit wholly inside the requested range and one analytical window. The backend
does not prorate, split, or infer measurement intervals from timestamp spacing.

## Response fields and states

The response contains one result per selected meter, in request order. The
root `analysis_interval_seconds` and legacy-compatible
`aggregation_interval_seconds` carry the same target window size. Each meter
result has a stable `result_id` for identical input and output; threshold
alerts carry stable `alert_id` values and their `meter_id`. IDs are content
identities, not database records. They can change when source data, provider
context, thresholds, or response content changes.

| Field | Meaning |
| --- | --- |
| `analysis_status` (root) | `complete` when every requested meter is complete, `partial` when results are mixed or any meter is incomplete/has insufficient history, and `empty` when every meter has no matching readings. |
| `analysis_status` (meter) | `complete`, `incomplete`, `insufficient_history`, or `empty`. These distinguish complete observations, partial window/coverage, no full analytical window, and no matching readings. |
| `source_reading_count` | Persisted readings selected for the meter before applying the incomplete-window policy. |
| `analyzed_reading_count` | Readings included in emitted aggregation windows. |
| `measurement_interval_seconds` | The single persisted interval when all selected records agree; null for mixed intervals or no readings. |
| `measurement_intervals_seconds` | Sorted distinct persisted intervals for selected records, in seconds. |
| `source_coverage_seconds` | Sum of persisted observation durations for selected readings, in seconds. Observations must be non-overlapping for aggregation. |
| `source_coverage_ratio` | `source_coverage_seconds / requested range duration`, capped at 1.0, for this meter. This is duration coverage, not a timestamp-spacing estimate. |
| `analyzed_coverage_seconds` | Sum of durations included by the chosen incomplete-window policy, in seconds. |
| `window_count`, `complete_window_count`, `incomplete_window_count` | Included windows and the complete/incomplete aligned windows found before policy filtering. |
| `energy` | Totals over analyzed observations, in kWh. Incomplete results can contain partial energy values; use `analysis_status` and coverage fields to qualify them. |
| `cost`, `carbon` | Complete per-meter totals only; otherwise null. See the separate status fields. |
| `cost_status`, `carbon_status` | `available`, `unavailable_context` (no provider configured), `insufficient_context` (provider does not cover every observation), `incomplete_coverage`, `insufficient_history`, or `empty`. |
| `alerts` | Business Logic threshold alerts only. Each item includes stable `alert_id`, `meter_id`, and `alert_source: "business_logic_threshold"`. It is `[]` when no thresholds fire; thresholds are empty by default. |

Cost fields use EUR and kWh. `total_cost_eur` is gross grid import cost;
`export_revenue_eur` is explicit export compensation; `net_cost_eur` is import
cost less export revenue. Cost is null if tariff/export policy is unavailable,
provider coverage is incomplete, or the selected readings do not cover the
requested range completely. Carbon fields use kg or tonnes CO2e and factors in
kg CO2e/kWh; the entire carbon result is null without complete explicit factor
coverage. Partial known values are never presented as complete totals.

The default providers are absent. The available reference tariff dataset does
not establish a timezone or export compensation policy, and the carbon dataset
does not establish verified meter-to-region coverage. No fallback rate,
timezone, export rate, or carbon factor is inferred. Provider interfaces allow
an operator with verified context to supply explicit values.

An empty range is HTTP 200 with root and per-meter status `empty`, zero counts,
null measurement interval, empty interval list, zero energy totals, null cost
and carbon, and empty alerts. An insufficient-history result is also HTTP 200,
but reports the selected reading counts, observed interval and incomplete
window count while marking status `insufficient_history`. These states are
distinct from unavailable provider context on an otherwise complete result.

## Complete response examples

### Successful analysis with verified providers

This example assumes configured tariff and carbon providers cover the reading,
and a threshold is explicitly configured. The default runtime has no such
providers or thresholds.

Request:

~~~json
{
  "meter_ids": ["M001"],
  "start": "2026-01-01T00:00:00",
  "end": "2026-01-01T00:15:00",
  "aggregation_interval_seconds": 900,
  "incomplete_window_policy": "include_partial",
  "analysis_mode": "business_logic"
}
~~~

Response (`200`):

~~~json
{
  "analysis_id": "768a44ee93060232feee6680ac90803bb68a2d799b0ee25960f1d69c4c85a4ee",
  "analysis_mode": "business_logic",
  "analysis_status": "complete",
  "meter_ids": ["M001"],
  "start": "2026-01-01T00:00:00",
  "end": "2026-01-01T00:15:00",
  "analysis_interval_seconds": 900,
  "aggregation_interval_seconds": 900,
  "incomplete_window_policy": "include_partial",
  "source_reading_count": 1,
  "analyzed_reading_count": 1,
  "results": [
    {
      "result_id": "098002cee182866787c3b2a204ab462502f8b8f8afc6fed14780eaee9bf2f686",
      "meter_id": "M001",
      "analysis_status": "complete",
      "source_reading_count": 1,
      "analyzed_reading_count": 1,
      "measurement_interval_seconds": 900,
      "measurement_intervals_seconds": [900],
      "source_coverage_seconds": 900,
      "source_coverage_ratio": 1.0,
      "analyzed_coverage_seconds": 900,
      "window_count": 1,
      "complete_window_count": 1,
      "incomplete_window_count": 0,
      "energy": {
        "total_energy_kwh": 0.0786175,
        "solar_generation_kwh": 0.0,
        "grid_import_kwh": 0.0786175,
        "grid_export_kwh": 0.0,
        "battery_charge_kwh": 0.0,
        "battery_discharge_kwh": 0.0,
        "net_grid_energy_kwh": 0.0786175
      },
      "cost": {
        "peak_energy_kwh": 0.0786175,
        "off_peak_energy_kwh": 0.0,
        "weekend_energy_kwh": 0.0,
        "peak_cost_eur": 0.0157235,
        "off_peak_cost_eur": 0.0,
        "weekend_cost_eur": 0.0,
        "total_cost_eur": 0.0157235,
        "theoretical_cost_eur": 0.0157235,
        "energy_savings_eur": 0.0,
        "savings_percentage": 0.0,
        "export_revenue_eur": 0.0,
        "net_cost_eur": 0.0157235
      },
      "cost_status": "available",
      "carbon": {
        "grid_import_kwh": 0.0786175,
        "emission_factor_kg_co2e_per_kwh": 0.4,
        "carbon_emissions_kg_co2e": 0.031447,
        "carbon_emissions_tonnes_co2e": 3.1447000000000006e-05,
        "method": "explicit"
      },
      "carbon_status": "available",
      "alerts": [
        {
          "alert_id": "17ac88ee004f5341da0983ee4c84d0281b2e9f3f77d235791469f9d50f7c2927",
          "meter_id": "M001",
          "alert_source": "business_logic_threshold",
          "alert_type": "threshold_power_w",
          "severity": "high",
          "timestamp": "2026-01-01T00:00:00",
          "message": "power_w exceeded the configured threshold: 314.4700 > 100.0000",
          "action": null
        }
      ]
    }
  ]
}
~~~

### Insufficient history

One 900-second reading cannot complete a 3,600-second window. With
`incomplete_window_policy: "exclude"`, its energy is not included:

~~~json
{
  "analysis_id": "6c4ea7c3c83d9300ac02dbf8a82492951c1a82fc089de504e90c35de29b93043",
  "analysis_mode": "business_logic",
  "analysis_status": "partial",
  "meter_ids": ["M001"],
  "start": "2026-01-01T00:00:00",
  "end": "2026-01-01T01:00:00",
  "analysis_interval_seconds": 3600,
  "aggregation_interval_seconds": 3600,
  "incomplete_window_policy": "exclude",
  "source_reading_count": 1,
  "analyzed_reading_count": 0,
  "results": [
    {
      "result_id": "d1f996c848190fc69b96dde1c07652c92d60882679cbad2a4df551a80a32c05b",
      "meter_id": "M001",
      "analysis_status": "insufficient_history",
      "source_reading_count": 1,
      "analyzed_reading_count": 0,
      "measurement_interval_seconds": 900,
      "measurement_intervals_seconds": [900],
      "source_coverage_seconds": 900,
      "source_coverage_ratio": 0.25,
      "analyzed_coverage_seconds": 0,
      "window_count": 0,
      "complete_window_count": 0,
      "incomplete_window_count": 1,
      "energy": {
        "total_energy_kwh": 0.0,
        "solar_generation_kwh": 0.0,
        "grid_import_kwh": 0.0,
        "grid_export_kwh": 0.0,
        "battery_charge_kwh": 0.0,
        "battery_discharge_kwh": 0.0,
        "net_grid_energy_kwh": 0.0
      },
      "cost": null,
      "cost_status": "insufficient_history",
      "carbon": null,
      "carbon_status": "insufficient_history",
      "alerts": []
    }
  ]
}
~~~

### Complete energy analysis with unavailable cost/carbon context

This is the default runtime behavior when raw telemetry forms a complete
window but no verified providers are configured:

~~~json
{
  "analysis_id": "0067bd6eed43494e9ffc719cf873e2f6fa5b6d8152e8e7a15ab0a8bb92c3dd93",
  "analysis_mode": "business_logic",
  "analysis_status": "complete",
  "meter_ids": ["M001"],
  "start": "2026-01-01T00:00:00",
  "end": "2026-01-01T00:15:00",
  "analysis_interval_seconds": 900,
  "aggregation_interval_seconds": 900,
  "incomplete_window_policy": "include_partial",
  "source_reading_count": 1,
  "analyzed_reading_count": 1,
  "results": [
    {
      "result_id": "ae56e982f52462a9b8db32ae6b0eedaa444f3158344cf94297bc25a98df5d5f2",
      "meter_id": "M001",
      "analysis_status": "complete",
      "source_reading_count": 1,
      "analyzed_reading_count": 1,
      "measurement_interval_seconds": 900,
      "measurement_intervals_seconds": [900],
      "source_coverage_seconds": 900,
      "source_coverage_ratio": 1.0,
      "analyzed_coverage_seconds": 900,
      "window_count": 1,
      "complete_window_count": 1,
      "incomplete_window_count": 0,
      "energy": {
        "total_energy_kwh": 0.0786175,
        "solar_generation_kwh": 0.0,
        "grid_import_kwh": 0.0786175,
        "grid_export_kwh": 0.0,
        "battery_charge_kwh": 0.0,
        "battery_discharge_kwh": 0.0,
        "net_grid_energy_kwh": 0.0786175
      },
      "cost": null,
      "cost_status": "unavailable_context",
      "carbon": null,
      "carbon_status": "unavailable_context",
      "alerts": []
    }
  ]
}
~~~

### Actual empty result

A known meter with no readings in the selected range is a successful empty
result, not a missing-meter error:

~~~json
{
  "analysis_id": "44fbba50a821431d4c1a6851c82ecf3cca9e9efc1f05ef2a49c7ff58e6e0be3c",
  "analysis_mode": "business_logic",
  "analysis_status": "empty",
  "meter_ids": ["M001"],
  "start": "2027-01-01T00:00:00",
  "end": "2027-01-01T01:00:00",
  "analysis_interval_seconds": 900,
  "aggregation_interval_seconds": 900,
  "incomplete_window_policy": "include_partial",
  "source_reading_count": 0,
  "analyzed_reading_count": 0,
  "results": [
    {
      "result_id": "9ad45d8d4f195ac0163362008bc4fadd4524f965841af881493e40033c47f407",
      "meter_id": "M001",
      "analysis_status": "empty",
      "source_reading_count": 0,
      "analyzed_reading_count": 0,
      "measurement_interval_seconds": null,
      "measurement_intervals_seconds": [],
      "source_coverage_seconds": 0,
      "source_coverage_ratio": 0.0,
      "analyzed_coverage_seconds": 0,
      "window_count": 0,
      "complete_window_count": 0,
      "incomplete_window_count": 0,
      "energy": {
        "total_energy_kwh": 0.0,
        "solar_generation_kwh": 0.0,
        "grid_import_kwh": 0.0,
        "grid_export_kwh": 0.0,
        "battery_charge_kwh": 0.0,
        "battery_discharge_kwh": 0.0,
        "net_grid_energy_kwh": 0.0
      },
      "cost": null,
      "cost_status": "empty",
      "carbon": null,
      "carbon_status": "empty",
      "alerts": []
    }
  ]
}
~~~

## Limits, paging, and consistency

The analysis request accepts at most 10 meters and 10,000 readings across the
entire request. At 10,001 or more it returns HTTP 413 with the observed count;
no partial analytical output is returned. Analysis input is ordered by
`(timestamp, meter_id)` and read with bounded pages of at most 1,000 records.
The analysis response itself is not paginated: a 200 response represents the
complete selected result, while an oversized request is an error.

The SQLAlchemy SQLite path reads count and pages in one explicit transaction;
the PostgreSQL path uses `REPEATABLE READ`, so each analysis reads one database
snapshot. The fallback repository interface pages with counts before and
after. It returns 409 if the count changes, but cannot detect same-count
replacement or every possible page shift. No stronger snapshot guarantee is
claimed for fallback repositories. Analysis output is on-demand and is not a
durable historical snapshot.

`GET /api/v1/readings` remains offset-paginated with `limit` up to 1,000 and
deterministic `(timestamp, meter_id)` ordering. `count` is the current page
length, not a total, and the response has no `complete` flag. For a stable
dataset, keep requesting pages with `offset += limit` while `count == limit`;
if the total is an exact multiple of `limit`, request the next empty page to
know there are no more rows. Separate page requests do not share a snapshot:
concurrent inserts or backfills can shift offsets, so this is best-effort
pagination, not a consistent export. Deduplicate by `(meter_id, timestamp)`.

## Errors

| HTTP | Meaning | Example body |
| --- | --- | --- |
| 404 | At least one selected meter is unknown. | `{"detail":"Unknown meter: M999"}` |
| 409 | A fallback repository detects a changed page count during the read. | `{"detail":{"code":"analysis_snapshot_changed","message":"Telemetry changed while the analysis was being read; retry"}}` |
| 413 | The request-wide reading limit was exceeded; the whole request is rejected. | `{"detail":{"code":"analysis_reading_limit_exceeded","message":"Analysis matched 10001 readings; limit is 10000","max_readings":10000,"requested_readings":10001}}` |
| 422 | Invalid body/range or an unsupported analytical window. | `{"detail":"Analysis start must be before end"}` |

Duplicate/empty meter IDs, more than 10 meter IDs, invalid/aware timestamps,
unsupported `analysis_mode`, and malformed request values are also rejected
with HTTP 422. A known meter with no readings is not a 404; it returns the
`empty` 200 response shown above.

## Telemetry interval metadata and WebSocket compatibility

`ProcessedReading.interval_seconds` is copied exactly from the persisted
`TelemetryReading.interval_seconds`. It is additive to the existing REST and
WebSocket processed-reading fields. It describes the source observation
duration in seconds; no timestamp spacing is used to infer it. Mixed source
intervals remain visible in analysis through `measurement_intervals_seconds`.
The WebSocket envelope stays `type`, `version`, and `data`; consumers may
ignore the additive field if they do not need it.

## Read-only execution and remaining features

Analysis reads raw persistent telemetry and runs synchronous Business Logic
work outside the event loop. MQTT callbacks only validate, persist, and publish
the existing WebSocket event; they do not invoke analysis or report generation.
Analysis never changes raw telemetry. The API does not expose report downloads,
report jobs, notifications, authentication, AI anomaly detection, AI alert
lifecycle, or recommendations. The existing processed telemetry anomaly fields
and summary `anomaly_count` remain null; threshold alerts are separate.

## OpenAPI

`contracts/openapi.json` is generated from the runtime FastAPI application and
contains the additive processed-reading interval field, typed analysis
request/response models, and documented status codes. WebSocket routes do not
appear in OpenAPI; their event contract is in
[`contracts/websocket.md`](../contracts/websocket.md).

~~~bash
.venv/bin/python -c \
  'import json; from app.main import app; print(json.dumps(app.openapi(), indent=2, sort_keys=True))' \
  > contracts/openapi.json
~~~
