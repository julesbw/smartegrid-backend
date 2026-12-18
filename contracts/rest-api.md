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

The current implementation uses in-memory telemetry storage and does not yet
provide authentication or persistent database storage.

The contract requires cross-team validation.
