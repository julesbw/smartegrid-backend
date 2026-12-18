# Frontend analytics integration

## Supported endpoints

- `GET /api/v1/summary` returns the existing aggregate energy summary for a
  time range and optional meter. Cost and emissions are nullable; anomaly
  count remains null.
- `POST /api/v1/analysis` returns typed, read-only Business Logic analysis and
  optional AI results for an explicit list of 1–10 meter IDs and a half-open
  time range. It accepts at most 10,000 readings across the complete request
  and rejects larger input with HTTP 413.

AI anomalies, spikes, wastage findings, retrospective hourly profiles,
recommendations, and AI alerts are nested in the selected meter's `ai_analysis`
object when `ai_analysis_mode` is `retrospective_batch` or `live_causal`.
Business Logic threshold alerts remain in the separate `alerts` array. There
are no report-download or notification endpoints. CSV/PDF report generation
is available only as an internal on-demand service operation.

## Analysis request

~~~json
{
  "meter_ids": ["M001"],
  "start": "2026-01-01T00:00:00",
  "end": "2026-01-01T01:00:00",
  "aggregation_interval_seconds": 900,
  "incomplete_window_policy": "include_partial",
  "analysis_mode": "business_logic",
  "ai_analysis_mode": null
}
~~~

`analysis_mode` may be omitted and defaults to `business_logic`. Meter IDs must
be unique and known. `start` is inclusive and `end` exclusive. Use naive ISO
timestamps with up to six fractional digits; the source timezone has not been
verified. For adjacent rolling windows, reuse the previous end as the next
start. Do not subtract milliseconds or assign a timezone. Set
`ai_analysis_mode` to `retrospective_batch` for historical profiles, wastage,
load shifting, and recommendations; set it to `live_causal` for chronological
anomaly and spike results. AI requires `aggregation_interval_seconds: 3600`.
Null or omission skips AI.

## Presentation states and metadata

Use the per-meter `analysis_status` and coverage fields together:

- `complete`: full aligned windows and complete requested-range coverage.
- `incomplete`: partial windows or incomplete requested-range coverage.
- `insufficient_history`: readings exist but no complete analytical window.
- `empty`: no matching readings for a known meter.

An empty result is HTTP 200 with zero counts and zero energy totals. It differs
from an unknown meter (404) and from unavailable cost/carbon context. Cost and
carbon outputs are either complete totals or null. Their separate status is
`available`, `unavailable_context`, `insufficient_context`,
`incomplete_coverage`, `insufficient_history`, or `empty`.

`analysis_interval_seconds` describes the target analytical window and equals
`aggregation_interval_seconds`. `measurement_interval_seconds` and
`measurement_intervals_seconds` are exact values copied from persisted source
records. The API does not infer observation durations from timestamp spacing.
Coverage durations are in seconds, energy is in kWh, cost is in EUR, and
carbon is in kg/tonnes CO2e with factors in kg CO2e/kWh.

Use `analysis_id` and per-meter `result_id` to identify returned results.
Threshold alerts include `alert_id`, `meter_id`, and
`alert_source: "business_logic_threshold"`. They are separate from AI
findings and AI alerts, which have stable IDs and `meter_id` associations in
`ai_analysis`. `ai_status` distinguishes `not_requested`, `complete`,
`incomplete_coverage`, `insufficient_history`, `empty`, and
`unavailable_context`. A non-null AI summary with `incomplete_coverage` covers
only the complete hourly input rows, not the entire requested range.

## Limits and consistency

The analysis response is complete and unpaginated. Analysis reads use one
SQLite transaction snapshot or PostgreSQL `REPEATABLE READ`. A custom fallback
repository uses bounded pages and count checks; a detected count change yields
409, but same-count replacements cannot be detected.

`GET /api/v1/readings` is offset paginated with a maximum page size of 1,000.
Its `count` is the current page length; there is no total or completeness
flag, and pages do not share a snapshot. Request pages until one is shorter
than the requested limit, including an extra empty page when the count is an
exact multiple. Concurrent insertions or backfills can shift offsets, so
multi-page synchronization is best-effort. Deduplicate observations by
`(meter_id, timestamp)` and retain source timestamp strings at microsecond
precision.

For complete JSON request/response examples, error bodies, provider semantics,
units, and full response field definitions, see the
[detailed analysis API contract](analysis-api.md). The additive telemetry
`interval_seconds` field is present in REST and WebSocket processed readings;
the WebSocket event envelope remains unchanged. WebSocket events are not
replayed, so recover missed history through REST.

No AI result is published over WebSocket. The API does not expose report
downloads, durable report jobs, or notification delivery. The analysis route
has no authentication in this academic prototype and must remain on a private
development network.

No verified tariff timezone, export compensation rate, or meter-to-region
carbon mapping is configured. Cost and carbon therefore remain null by
default. No historical timezone is inferred.
