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

Response model: ReadingsResponse

## 6. Energy Summary

GET /api/v1/summary

Query parameters:

| Parameter | Type     | Required |
| --------- | -------- | -------- |
| meter_id  | string   | No       |
| start     | datetime | Yes      |
| end       | datetime | Yes      |

If meter_id is omitted, the summary includes all
authorized meters.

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
  "incomplete_window_policy": "include_partial"
}
~~~

All fields are required. Meter selection must contain 1–10 distinct known
meters. `start` is inclusive and `end` exclusive; both timestamps must be
naive because the source timezone has not been established. The interval is a
positive number of seconds. The incomplete-window policy is `exclude` or
`include_partial`.

The request is read-only and selects persistent raw telemetry for the given
meters and time range. It allows up to 10,000 matching readings across the
whole request, processed in deterministic pages of up to 1,000. Larger
requests are rejected without truncation. See
[analysis-api.md](../docs/analysis-api.md) for aggregation semantics, units,
response fields, context provider rules, and error response bodies.

Response model: `AnalysisResponse`, containing per-meter energy, optional
cost/carbon results, counts, and Business Logic threshold alerts. Cost and
carbon are null when provider context is missing or incomplete. Alerts are
distinct from AI anomaly results.

Error responses:

- 404: Unknown meter or no readings in range.
- 409: The fallback paged repository detected concurrent change.
- 413: Request-wide reading limit exceeded. The detail contains `code`,
  `message`, `max_readings`, and `requested_readings`.
- 422: Validation or analytical aggregation error.

## Error Responses

- 400: Invalid request.
- 401: Authentication required.
- 403: Insufficient permissions.
- 404: Resource not found.
- 422: Validation error.
- 500: Internal server error.
- 503: Service unavailable.

## Security

Authentication and authorization requirements
will be coordinated with the security team.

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
