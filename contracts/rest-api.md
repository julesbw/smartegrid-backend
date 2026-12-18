# REST API Contract

Version: 1.0.0-draft

## Base URL

http://localhost:8000

## API Prefix

/api/v1

## General Conventions

- JSON responses.
- snake_case field names.
- ISO 8601 timestamps.
- UTC is the target timezone, but current historical measurement timestamps
  and query filters remain naive until the source timezone is confirmed.
- The backend does not silently assign a timezone to historical measurements.
- Missing analytical results are represented as null.
- Time ranges use an inclusive start and exclusive end.

## 1. Health Check

GET /health

Returns the application status and version.

Response model: HealthResponse

## 2. List Meters

GET /api/v1/meters

Returns the available smart meters and their metadata.

Response model: MeterListResponse

## 3. Get Meter by ID

GET /api/v1/meters/{meter_id}

Returns the metadata of a specific smart meter.

Path parameters:

| Parameter | Type   | Required |
| --------- | ------ | -------- |
| meter_id  | string | Yes      |

Example:

GET /api/v1/meters/M001

Response model: Meter

Error responses:

- 404: Meter not found.

## 4. Latest Readings

GET /api/v1/meters/latest

Returns the latest processed reading for each
available meter.

Response model: LatestReadingsResponse

Meters without readings are not included.

## 5. Historical Readings

GET /api/v1/readings

Query parameters:

| Parameter | Type     | Required | Default |
| --------- | -------- | -------- | ------- |
| meter_id  | string   | No       | null    |
| start     | datetime | No       | null    |
| end       | datetime | No       | null    |
| limit     | integer  | No       | 100     |
| offset    | integer  | No       | 0       |

Example:

GET /api/v1/readings?meter_id=M001&limit=100&offset=0

The maximum limit is 1000.

Readings are ordered by timestamp and meter_id.

The count field represents the number of records
returned in the current response.

Each processed reading includes additive `interval_seconds` metadata copied
from its persisted source record. It is the observation duration in seconds;
the backend does not infer it from timestamp spacing. Separate offset pages do
not share a database snapshot. See
[`analysis-api.md`](../docs/analysis-api.md#limits-paging-and-consistency)
for the page completeness and consistency limits.

Response model: ReadingsResponse

## 6. Energy Summary

GET /api/v1/summary

Query parameters:

| Parameter | Type     | Required |
| --------- | -------- | -------- |
| meter_id  | string   | No       |
| start     | datetime | Yes      |
| end       | datetime | Yes      |

If meter_id is omitted, the summary includes all configured meters.

Response model: EnergySummary

Energy consumption is aggregated using the sum
of energy_kwh.

Average power is calculated from total energy
divided by total observed duration, accounting
for measurement intervals and meter coverage.

Peak power represents the highest observed
individual meter power.

Analytical values must remain null when their
calculation is unavailable or incomplete.

The summary reads from persistent raw telemetry through bounded meter and
time-range queries. It is limited to 10 meters; invalid meter scope returns
400. A match above 10,000 readings returns 413 with the same
`analysis_reading_limit_exceeded` detail used by the analysis endpoint. A
fallback repository that detects a concurrent count change returns 409.
Complete verified tariff and carbon
context may populate `total_cost_eur` and `total_emissions_kg_co2e`; both stay
null when required context is unavailable or incomplete. `anomaly_count` stays
null.

## 7. On-demand Analysis

POST /api/v1/analysis

The request is a typed `AnalysisRequest`:

~~~json
{
  "meter_ids": ["M001"],
  "start": "2026-01-01T00:00:00",
  "end": "2026-01-02T00:00:00",
  "aggregation_interval_seconds": 3600,
  "incomplete_window_policy": "include_partial",
  "analysis_mode": "business_logic",
  "ai_analysis_mode": "retrospective_batch"
}
~~~

Meter selection, time range, aggregation interval, and incomplete-window policy
are required. `analysis_mode` is optional and defaults to `business_logic`, the
Business Logic mode. Meter selection must contain 1–10 distinct known meters.
`start` is inclusive and `end` exclusive; both timestamps must be naive because
the source timezone has not been established. Up to microsecond timestamp
precision is supported. Use adjacent boundaries directly without subtracting
a unit of time. The interval is a positive number of seconds. The
incomplete-window policy is `exclude` or `include_partial`.

Optional `ai_analysis_mode` selects `retrospective_batch` or `live_causal`;
omission or null skips AI analysis. Selecting an AI mode requires a
3600-second analysis interval. Results remain per meter, include explicit
coverage and insufficiency states, and keep AI findings/alerts separate from
Business Logic threshold alerts. See the analysis guide for all typed AI
fields and exact examples.

The request is read-only and selects persistent raw telemetry for the given
meters and time range. It allows up to 10,000 matching readings across the
whole request, processed in deterministic pages of up to 1,000. Larger
requests are rejected without truncation. See
[analysis-api.md](../docs/analysis-api.md) for aggregation semantics, units,
response fields, context provider rules, and error response bodies.

The read-only response model is `AnalysisResponse`, with explicit Business
Logic mode and interval, optional AI mode, analyzed range, stable
analysis/per-meter/AI identities, per-meter statuses, persisted measurement
interval metadata, coverage/counts, energy units, nullable cost/carbon totals
and context statuses, Business Logic threshold alerts, and optional typed AI
summaries, profiles, findings, recommendations, and alerts. It never mutates
raw telemetry. Cost and carbon are null when context is missing, incomplete,
or the selected readings do not completely cover the requested range. AI
alerts are distinct from threshold alerts. The endpoint response is complete
and not paginated.

Error responses:

- 404: Unknown meter. A known meter with no readings returns HTTP 200 with
  `analysis_status: "empty"`.
- 409: A fallback paged repository detected a concurrent count change; the
  fallback cannot detect every same-count change.
- 413: Request-wide reading limit exceeded. The detail contains `code`,
  `message`, `max_readings`, and `requested_readings`. The limit is 10,000
  across all selected meters; oversized requests are rejected in full.
- 422: Validation or analytical aggregation error.

SQLite and PostgreSQL use one bounded database snapshot for analysis reads
(explicit SQLite read transaction and PostgreSQL `REPEATABLE READ`). Fallback
repositories use bounded pages and count checks; see the detailed consistency
limits and complete JSON response examples in
[`analysis-api.md`](../docs/analysis-api.md).

## Error Responses

Route-specific errors are listed with each endpoint. Analysis can return 404
for unknown meters, 409 when a fallback repository detects a changed page
count, 413 when the complete request exceeds the 10,000-reading limit, and
422 for request or aggregation validation. Authentication is not implemented;
clients must not expect 401 or 403 authorization responses.

## Security

The academic prototype has no authentication or authorization. Keep it on a
private development network and do not expose it publicly.

## Implementation Status

The initial REST API is implemented under the `/api/v1` prefix:

- `GET /api/v1/meters`
- `GET /api/v1/meters/{meter_id}`
- `GET /api/v1/meters/latest`
- `GET /api/v1/readings`
- `GET /api/v1/summary`
- `POST /api/v1/analysis`

Telemetry is persisted through the configured SQLite or PostgreSQL
repositories. Analytical costs and emissions remain unavailable by default
until a caller supplies complete, verified provider context. The API does not
provide authentication. OpenAPI is generated in `contracts/openapi.json` from
the FastAPI runtime application.

The contract requires cross-team validation.
