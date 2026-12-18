# SmartEGrid Frontend Integration Guide

Version: 1.0.0

This guide describes the frontend-facing behavior of the currently implemented
SmartEGrid backend. The backend exposes HTTP endpoints under /api/v1 and a
server-to-client WebSocket at /ws/live.

The generated HTTP contract is available at
[contracts/openapi.json](../contracts/openapi.json). The OpenAPI document does
not describe WebSocket routes; the WebSocket contract is documented in this
guide and in [contracts/websocket.md](../contracts/websocket.md).

## 1. Backend setup

### Requirements

- Python 3.10 or later. The validated environment uses Python 3.15.3.
- [uv](https://docs.astral.sh/uv/).
- Docker and Docker Compose for the local Mosquitto broker.
- A browser-based frontend served from a configured CORS origin.

Telemetry is stored in the configured SQLite database by default, or in
PostgreSQL when `DATABASE_URL` selects it. WebSocket connections remain
process-local, so run exactly one FastAPI worker.

### Install the backend

Run these commands from the repository root. If .venv already exists, skip
the creation command.

~~~bash
uv venv .venv
uv pip install --python .venv/bin/python -r requirements.txt
~~~

The project intentionally uses requirements.txt; it does not require a
pyproject.toml or uv.lock.

### Start Mosquitto

~~~bash
docker compose up -d mosquitto
docker compose ps
~~~

The development broker is exposed at 127.0.0.1:1883.

### Start FastAPI

In a separate terminal:

~~~bash
.venv/bin/python -m uvicorn app.main:app \
  --host 127.0.0.1 \
  --port 8000 \
  --workers 1
~~~

The HTTP base URL is http://localhost:8000. The backend lifespan starts the
MQTT consumer and initializes the shared WebSocket ConnectionManager.

### Start the simulator

In another terminal:

~~~bash
.venv/bin/python -m simulator.main
~~~

The simulator publishes the dataset through MQTT. To change the delay between
simulation cycles:

~~~bash
PUBLISH_INTERVAL=1 .venv/bin/python -m simulator.main
~~~

### Inspect live WebSocket events

~~~bash
.venv/bin/python scripts/test_websocket.py \
  --url ws://localhost:8000/ws/live
~~~

Stop the backend and simulator with Ctrl+C, then stop Mosquitto with:

~~~bash
docker compose down
~~~

### Backend environment variables

| Variable | Default | Used by | Meaning |
| --- | --- | --- | --- |
| ENVIRONMENT | development | Backend configuration | Current environment label; no environment-specific behavior is implemented yet. |
| MQTT_HOST | 127.0.0.1 | FastAPI consumer and simulator publisher | MQTT broker hostname or address. |
| MQTT_PORT | 1883 | FastAPI consumer and simulator publisher | MQTT broker port. |
| DATABASE_URL | sqlite+aiosqlite:///./data/smartegrid_runtime.db | FastAPI | Persistent SQLite or PostgreSQL async connection URL. Apply Alembic migrations before starting the API. |
| CORS_ORIGINS | http://localhost:5173,http://127.0.0.1:5173 | FastAPI | Comma-separated browser origins permitted for REST requests. |
| PUBLISH_INTERVAL | 5 | Simulator only | Seconds between simulator cycles; it does not change the dataset measurement interval. |

For a remote deployment, set MQTT_HOST, MQTT_PORT, and CORS_ORIGINS for that
environment. The frontend VITE_* variables described below are not backend
environment variables.

### Single-worker requirement

Use --workers 1. Multiple workers would create separate MQTT consumers and
WebSocket connection managers. Telemetry remains persistent in the shared
database, but MQTT subscription and live event coordination are process-local.

## 2. REST API reference

### Common rules

- HTTP base URL: http://localhost:8000 in local development.
- API base URL: http://localhost:8000/api/v1.
- Responses use JSON and snake_case field names.
- Datetimes use ISO 8601 strings. Current simulator measurement timestamps
  are naive values such as 2026-01-01T00:00:00; they do not carry timezone
  information.
- Historical ranges use an inclusive start and exclusive end.
- Query timestamps preserve up to microsecond precision. For adjacent rolling
  windows, pass the previous exclusive end directly as the next start; do not
  subtract a millisecond. Avoid JavaScript `Date.parse` for ordering these
  timestamps because it only preserves milliseconds.
- GET /api/v1/readings is ordered by timestamp, then meter_id.
- Pagination uses limit and offset. The response count is the number of
  records in that response page, not a total count for all matching rows.
- Separate historical pages do not share a snapshot. Concurrent inserts or
  backfills can shift offsets; offset pagination is best-effort, not a
  consistent export.
- No REST endpoint mutates backend state.

### Response schemas

#### Meter

~~~typescript
interface Meter {
  meter_id: string;
  building_id: string;
  building_type: string;
  name: string | null;
}
~~~

name may be null when meter metadata does not include a display name.

#### ProcessedReading

~~~typescript
interface ProcessedReading {
  meter_id: string;
  building_type: string;
  timestamp: string;
  interval_seconds: number;
  power_w: number;
  energy_kwh: number;
  solar_generation_kwh: number;
  tariff_band: string | null;
  estimated_cost_eur: number | null;
  grid_emissions_kg_co2e: number | null;
  anomaly: 0 | 1 | null;
  anomaly_type: string | null;
}
~~~

`interval_seconds` is copied from the persisted source record and describes
that reading's measurement duration. The backend never infers it from
timestamp spacing. The HTTP and WebSocket processed-reading schema does not
expose the original MQTT `published_at`, voltage, current, occupancy, battery,
or grid import/export fields.

Units:

| Field | Unit or meaning |
| --- | --- |
| interval_seconds | Source observation duration in seconds. |
| power_w | Instantaneous/observed meter power in watts (W). |
| energy_kwh | Energy represented by the observation in kilowatt-hours (kWh). |
| solar_generation_kwh | Solar generation represented by the observation in kWh. |
| estimated_cost_eur | Estimated cost in euros, currently null. |
| grid_emissions_kg_co2e | Grid emissions in kg CO2e, currently null. |
| anomaly | null in the telemetry projection; AI findings are separate results from `POST /api/v1/analysis`. |

#### Collection and summary responses

~~~typescript
interface MeterListResponse {
  count: number;
  data: Meter[];
}

interface LatestReadingsResponse {
  count: number;
  data: ProcessedReading[];
}

interface ReadingsResponse {
  meter_id: string | null;
  start: string | null;
  end: string | null;
  count: number;
  limit: number;
  offset: number;
  data: ProcessedReading[];
}

interface EnergySummary {
  meter_id: string | null;
  start: string;
  end: string;
  reading_count: number;
  total_energy_kwh: number;
  average_power_w: number | null;
  peak_power_w: number | null;
  total_solar_generation_kwh: number;
  total_cost_eur: number | null;
  total_emissions_kg_co2e: number | null;
  anomaly_count: number | null;
}
~~~

### GET /health

Returns the application status and version. This is outside the /api/v1
prefix.

~~~bash
curl http://localhost:8000/health
~~~

Representative response:

~~~json
{
  "status": "ok",
  "version": "0.1.0"
}
~~~

status: "ok" is an application health response; it does not expose the
current MQTT connection state.

### GET /api/v1/meters

Returns all meter metadata. It has no query parameters.

~~~bash
curl http://localhost:8000/api/v1/meters
~~~

Representative local response:

~~~json
{
  "count": 10,
  "data": [
    {
      "meter_id": "M001",
      "building_id": "B001",
      "building_type": "Home",
      "name": null
    },
    {
      "meter_id": "M002",
      "building_id": "B002",
      "building_type": "Home",
      "name": null
    },
    {
      "meter_id": "M003",
      "building_id": "B003",
      "building_type": "Home",
      "name": null
    },
    {
      "meter_id": "M004",
      "building_id": "B004",
      "building_type": "Home",
      "name": null
    },
    {
      "meter_id": "M005",
      "building_id": "B005",
      "building_type": "Home",
      "name": null
    },
    {
      "meter_id": "M006",
      "building_id": "B006",
      "building_type": "Office",
      "name": null
    },
    {
      "meter_id": "M007",
      "building_id": "B007",
      "building_type": "Office",
      "name": null
    },
    {
      "meter_id": "M008",
      "building_id": "B008",
      "building_type": "Office",
      "name": null
    },
    {
      "meter_id": "M009",
      "building_id": "B009",
      "building_type": "Office",
      "name": null
    },
    {
      "meter_id": "M010",
      "building_id": "B010",
      "building_type": "Office",
      "name": null
    }
  ]
}
~~~

### GET /api/v1/meters/{meter_id}

Returns one meter by its string identifier.

~~~bash
curl http://localhost:8000/api/v1/meters/M001
~~~

Response:

~~~json
{
  "meter_id": "M001",
  "building_id": "B001",
  "building_type": "Home",
  "name": null
}
~~~

Path parameter:

| Parameter | Type | Required |
| --- | --- | --- |
| meter_id | string | Yes |

### GET /api/v1/meters/latest

Returns the latest processed reading for each meter that has at least one
stored reading. Meters with no reading are omitted. The result is sorted by
meter_id.

~~~bash
curl http://localhost:8000/api/v1/meters/latest
~~~

Representative response:

~~~json
{
  "count": 2,
  "data": [
    {
      "meter_id": "M001",
      "building_type": "Home",
      "timestamp": "2026-01-01T00:15:00",
      "interval_seconds": 900,
      "power_w": 314.47,
      "energy_kwh": 0.07862,
      "solar_generation_kwh": 0.0,
      "tariff_band": null,
      "estimated_cost_eur": null,
      "grid_emissions_kg_co2e": null,
      "anomaly": null,
      "anomaly_type": null
    },
    {
      "meter_id": "M006",
      "building_type": "Office",
      "timestamp": "2026-01-01T00:15:00",
      "interval_seconds": 900,
      "power_w": 800.0,
      "energy_kwh": 0.2,
      "solar_generation_kwh": 0.0,
      "tariff_band": null,
      "estimated_cost_eur": null,
      "grid_emissions_kg_co2e": null,
      "anomaly": null,
      "anomaly_type": null
    }
  ]
}
~~~

### GET /api/v1/readings

Returns historical processed readings with offset pagination.

~~~bash
curl 'http://localhost:8000/api/v1/readings?meter_id=M001&start=2026-01-01T00:00:00&end=2026-01-01T01:00:00&limit=100&offset=0'
~~~

Query parameters:

| Parameter | Type | Required | Default | Constraints and meaning |
| --- | --- | --- | --- | --- |
| meter_id | string | No | null | Restrict results to one meter. |
| start | ISO date-time string | No | null | Inclusive lower bound. |
| end | ISO date-time string | No | null | Exclusive upper bound. |
| limit | integer | No | 100 | Minimum 1, maximum 1000. |
| offset | integer | No | 0 | Must be >= 0. |

Representative response:

~~~json
{
  "meter_id": "M001",
  "start": "2026-01-01T00:00:00",
  "end": "2026-01-01T00:30:00",
  "count": 2,
  "limit": 100,
  "offset": 0,
  "data": [
    {
      "meter_id": "M001",
      "building_type": "Home",
      "timestamp": "2026-01-01T00:00:00",
      "interval_seconds": 900,
      "power_w": 314.47,
      "energy_kwh": 0.07862,
      "solar_generation_kwh": 0.0,
      "tariff_band": null,
      "estimated_cost_eur": null,
      "grid_emissions_kg_co2e": null,
      "anomaly": null,
      "anomaly_type": null
    },
    {
      "meter_id": "M001",
      "building_type": "Home",
      "timestamp": "2026-01-01T00:15:00",
      "interval_seconds": 900,
      "power_w": 400.0,
      "energy_kwh": 0.1,
      "solar_generation_kwh": 0.0,
      "tariff_band": null,
      "estimated_cost_eur": null,
      "grid_emissions_kg_co2e": null,
      "anomaly": null,
      "anomaly_type": null
    }
  ]
}
~~~

There is no total-result field or `complete` flag. For a stable dataset,
request pages while `count === limit`, using `offset += limit`; if the total
is an exact multiple of `limit`, request one more empty page. Separate pages
do not share a snapshot. Concurrent inserts or backfills can shift offsets,
so this is best-effort pagination, not a consistent export. Deduplicate by
`(meter_id, timestamp)`.

Do not append Z to the current simulated timestamps. A timezone-aware query is
rejected because the source timezone has not been verified. Range boundaries
retain microseconds and follow `[start, end)` exactly.

### GET /api/v1/summary

Returns aggregate indicators for a required time interval and an optional
meter.

~~~bash
curl 'http://localhost:8000/api/v1/summary?start=2026-01-01T00:00:00&end=2026-01-02T00:00:00&meter_id=M001'
~~~

Query parameters:

| Parameter | Type | Required | Default | Meaning |
| --- | --- | --- | --- | --- |
| start | ISO date-time string | Yes | — | Inclusive start of the interval. |
| end | ISO date-time string | Yes | — | Exclusive end of the interval. Must be after start. |
| meter_id | string | No | null | Restrict the calculation to one meter. |

Representative response:

~~~json
{
  "meter_id": "M001",
  "start": "2026-01-01T00:00:00",
  "end": "2026-01-02T00:00:00",
  "reading_count": 2,
  "total_energy_kwh": 0.3,
  "average_power_w": 600.0,
  "peak_power_w": 800.0,
  "total_solar_generation_kwh": 0.0,
  "total_cost_eur": null,
  "total_emissions_kg_co2e": null,
  "anomaly_count": null
}
~~~

An empty valid interval returns reading_count: 0, total_energy_kwh: 0,
total_solar_generation_kwh: 0, and null for average_power_w and peak_power_w.
The default runtime has no verified tariff or carbon provider, so its summary
cost and emissions fields remain null. With complete explicit providers,
those summary fields contain totals calculated from the selected raw
telemetry. See [the analysis API guide](analysis-api.md) for the typed,
meter-scoped `POST /api/v1/analysis` operation and its limits and response.

### Error responses

The application currently exposes these practical error behaviors:

| Status | Example condition | Representative body |
| --- | --- | --- |
| 400 | Invalid time range or timezone-aware filter | {"detail":"Invalid time range"} |
| 404 | Unknown meter path | {"detail":"Meter not found"} |
| 404 | Unknown meter_id in summary | {"detail":"Meter not found: M999"} |
| 409 | Analysis paging detects a concurrent change | {"detail":{"code":"analysis_snapshot_changed","message":"..."}} |
| 413 | Summary scope exceeds the bounded reading limit | {"detail":{"code":"analysis_reading_limit_exceeded","max_readings":10000,"requested_readings":N,"message":"..."}} |
| 422 | Missing required query, malformed date-time, or invalid limit/offset | {"detail":[{"loc":["query","start"],"msg":"Field required","type":"missing"}]} |
| 500 | Unexpected server failure | Framework/server error response; not a normal application contract. |

The existing API does not implement authentication, so 401 and 403 are not
currently emitted by these endpoints. A service-unavailable 503 is also not
explicitly implemented.

## 3. WebSocket integration

### Connection URL

Local development:

~~~text
ws://localhost:8000/ws/live
~~~

The route is intentionally not under /api/v1.

### Event envelope

~~~typescript
interface TelemetryUpdatedEvent {
  type: "telemetry.updated";
  version: "1.0";
  data: ProcessedReading[];
}
~~~

data must contain at least one valid ProcessedReading. The current MQTT
consumer publishes one reading per event, but the contract allows batched
events. Always iterate over data; do not assume a single item.

Example:

~~~json
{
  "type": "telemetry.updated",
  "version": "1.0",
  "data": [
    {
      "meter_id": "M001",
      "building_type": "Home",
      "timestamp": "2026-01-01T00:15:00",
      "interval_seconds": 900,
      "power_w": 314.47,
      "energy_kwh": 0.07862,
      "solar_generation_kwh": 0.0,
      "tariff_band": null,
      "estimated_cost_eur": null,
      "grid_emissions_kg_co2e": null,
      "anomaly": null,
      "anomaly_type": null
    }
  ]
}
~~~

### Lifecycle and delivery behavior

- The backend accepts a WebSocket and starts independent sender and receiver
  tasks.
- Client-to-server messages are currently ignored; the connection is for
  server-to-client telemetry.
- Each client has an independent bounded queue of 256 events.
- Queue insertion is non-blocking, so a slow client cannot block MQTT
  ingestion or other clients.
- Events are ordered within a client's queue.
- Queue overflow disconnects the slow client.
- A send taking longer than 10 seconds disconnects the client.
- Manager-triggered shutdown and slow-client closure use WebSocket close code
  1013 with a reconnect/recovery message.
- There is no heartbeat, cursor, replay, or durable event backlog.

### Reconnection and REST recovery

The frontend should reconnect automatically after close, including close code
1013. After every successful connection, fetch the latest REST snapshot and
merge it into the current state:

~~~text
GET /api/v1/meters/latest
~~~

Use /api/v1/readings to recover a historical range when the frontend needs
more than the latest value. WebSocket events missed while disconnected are not
replayed by the backend.

### Duplicate and out-of-order readings

The backend deduplicates storage by (meter_id, timestamp). Replaying an already
ingested reading does not produce another stored reading or another telemetry
event. The frontend should still deduplicate its own historical and live
collections because a REST recovery response and a WebSocket event can refer
to the same observation.

The repository updates its latest-per-meter value only when the incoming
timestamp is newer. Out-of-order readings may still be stored and published,
so the frontend must never replace a newer per-meter value with an older one.

## 4. React and TypeScript examples

The examples below use native fetch, the browser WebSocket API, and React state
updates. They intentionally do not add a frontend dependency.

### Frontend environment variables

Create a frontend .env.local file:

~~~dotenv
VITE_API_BASE_URL=http://localhost:8000/api/v1
VITE_WS_URL=ws://localhost:8000/ws/live
~~~

These are frontend build-time variables. They are not read by the backend. For
an HTTPS deployment, use the corresponding reachable API host and a wss://
WebSocket URL.

### TypeScript interfaces

These interfaces mirror the actual response and event models:

~~~typescript
export interface Meter {
  meter_id: string;
  building_id: string;
  building_type: string;
  name: string | null;
}

export interface ProcessedReading {
  meter_id: string;
  building_type: string;
  timestamp: string;
  interval_seconds: number;
  power_w: number;
  energy_kwh: number;
  solar_generation_kwh: number;
  tariff_band: string | null;
  estimated_cost_eur: number | null;
  grid_emissions_kg_co2e: number | null;
  anomaly: 0 | 1 | null;
  anomaly_type: string | null;
}

export interface MeterListResponse {
  count: number;
  data: Meter[];
}

export interface LatestReadingsResponse {
  count: number;
  data: ProcessedReading[];
}

export interface ReadingsResponse {
  meter_id: string | null;
  start: string | null;
  end: string | null;
  count: number;
  limit: number;
  offset: number;
  data: ProcessedReading[];
}

export interface EnergySummary {
  meter_id: string | null;
  start: string;
  end: string;
  reading_count: number;
  total_energy_kwh: number;
  average_power_w: number | null;
  peak_power_w: number | null;
  total_solar_generation_kwh: number;
  total_cost_eur: number | null;
  total_emissions_kg_co2e: number | null;
  anomaly_count: number | null;
}

export interface TelemetryUpdatedEvent {
  type: "telemetry.updated";
  version: "1.0";
  data: ProcessedReading[];
}

export type LatestByMeter = Record<string, ProcessedReading>;
~~~

Keep timestamps as strings at the API boundary. Do not convert a simulated
timestamp to Date.toISOString() for a backend query, because that adds Z and
produces a timezone-aware filter that the current service rejects.

### API client configuration

~~~typescript
const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL ??
  "http://localhost:8000/api/v1"
).replace(/\/$/, "");

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly body: unknown,
  ) {
    super(message);
  }
}

async function requestJson<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const response = await fetch(API_BASE_URL + path, {
    ...init,
    headers: {
      Accept: "application/json",
      ...(init?.headers ?? {}),
    },
  });

  const body: unknown = await response.json().catch(() => undefined);

  if (!response.ok) {
    throw new ApiError(
      "SmartEGrid request failed: " + response.status,
      response.status,
      body,
    );
  }

  return body as T;
}
~~~

### Fetch meter metadata

~~~typescript
export async function fetchMeters(): Promise<Meter[]> {
  const response = await requestJson<MeterListResponse>("/meters");
  return response.data;
}

export async function fetchMeter(meterId: string): Promise<Meter> {
  return requestJson<Meter>(
    "/meters/" + encodeURIComponent(meterId),
  );
}
~~~

### Fetch latest and historical readings

~~~typescript
export async function fetchLatestReadings(): Promise<LatestReadingsResponse> {
  return requestJson<LatestReadingsResponse>("/meters/latest");
}

export interface HistoricalQuery {
  meterId?: string;
  start?: string;
  end?: string;
  limit?: number;
  offset?: number;
}

export async function fetchHistoricalReadings(
  query: HistoricalQuery = {},
): Promise<ReadingsResponse> {
  const params = new URLSearchParams();

  if (query.meterId) params.set("meter_id", query.meterId);
  if (query.start) params.set("start", query.start);
  if (query.end) params.set("end", query.end);
  if (query.limit !== undefined) params.set("limit", String(query.limit));
  if (query.offset !== undefined) params.set("offset", String(query.offset));

  const suffix = params.toString();
  return requestJson<ReadingsResponse>(
    "/readings" + (suffix ? "?" + suffix : ""),
  );
}
~~~

Use dataset timestamps directly:

~~~typescript
const page = await fetchHistoricalReadings({
  meterId: "M001",
  start: "2026-01-01T00:00:00",
  end: "2026-01-02T00:00:00",
  limit: 100,
  offset: 0,
});
~~~

To fetch all pages, continue while page.data.length === page.limit. The
backend does not return a total matching-row count.

### Fetch an energy summary

~~~typescript
export async function fetchEnergySummary(
  start: string,
  end: string,
  meterId?: string,
): Promise<EnergySummary> {
  const params = new URLSearchParams({ start, end });
  if (meterId) params.set("meter_id", meterId);

  return requestJson<EnergySummary>(
    "/summary?" + params.toString(),
  );
}

const summary = await fetchEnergySummary(
  "2026-01-01T00:00:00",
  "2026-01-02T00:00:00",
  "M001",
);
~~~

### Merge latest readings by meter_id

Use one merge function for REST snapshots and WebSocket events. It retains
each meter independently and only accepts a strictly newer timestamp.

~~~typescript
function isNewer(
  incoming: ProcessedReading,
  current: ProcessedReading,
): boolean {
  // Backend timestamps are naive ISO values with up to six fractional digits.
  // Canonicalize the fraction before lexical comparison to retain microseconds.
  const normalize = (value: string): string => {
    const [date, time] = value.split("T");
    const match = /^(\d{2}:\d{2}:\d{2})(?:\.(\d{1,6}))?$/.exec(time ?? "");
    if (!match) return value;
    return `${date}T${match[1]}.${(match[2] ?? "").padEnd(6, "0")}`;
  };

  return normalize(incoming.timestamp) > normalize(current.timestamp);
}

export function mergeLatestReadings(
  current: LatestByMeter,
  incoming: readonly ProcessedReading[],
): LatestByMeter {
  let next = current;

  for (const reading of incoming) {
    const previous = next[reading.meter_id];

    if (!previous || isNewer(reading, previous)) {
      next = {
        ...next,
        [reading.meter_id]: reading,
      };
    }
  }

  return next;
}
~~~

Do not use this replacement pattern for a live update:

~~~typescript
// Incorrect: removes meters not present in the current event.
setLatest(Object.fromEntries(event.data.map((r) => [r.meter_id, r])));
~~~

Use a functional update instead:

~~~typescript
setLatest((current) => mergeLatestReadings(current, event.data));
~~~

### Deduplicate historical readings

The backend identity for a stored observation is (meter_id, timestamp). Use
the same identity in frontend history state.

~~~typescript
export function readingKey(reading: ProcessedReading): string {
  return reading.meter_id + "\u0000" + reading.timestamp;
}

export function mergeHistoricalReadings(
  current: readonly ProcessedReading[],
  incoming: readonly ProcessedReading[],
): ProcessedReading[] {
  const byKey = new Map(
    current.map((reading) => [readingKey(reading), reading]),
  );

  for (const reading of incoming) {
    byKey.set(readingKey(reading), reading);
  }

  return [...byKey.values()].sort((left, right) => {
    const timeOrder = left.timestamp.localeCompare(right.timestamp);
    return timeOrder || left.meter_id.localeCompare(right.meter_id);
  });
}
~~~

This handles overlap between adjacent REST pages, a REST recovery snapshot, and
a WebSocket event received for the same meter and timestamp.

### Validate and connect to the WebSocket

~~~typescript
const WS_URL = (
  import.meta.env.VITE_WS_URL ??
  "ws://localhost:8000/ws/live"
).replace(/\/$/, "");

function isTelemetryUpdatedEvent(
  value: unknown,
): value is TelemetryUpdatedEvent {
  if (!value || typeof value !== "object") return false;

  const candidate = value as Partial<TelemetryUpdatedEvent>;
  return (
    candidate.type === "telemetry.updated" &&
    candidate.version === "1.0" &&
    Array.isArray(candidate.data)
  );
}

export function subscribeToTelemetry(
  onEvent: (event: TelemetryUpdatedEvent) => void,
  onStatus: (status: "connecting" | "open" | "closed") => void,
  onReconnected?: () => void | Promise<void>,
): () => void {
  let socket: WebSocket | null = null;
  let stopped = false;
  let retry = 0;
  let reconnectTimer: ReturnType<typeof setTimeout> | undefined;
  let stableTimer: ReturnType<typeof setTimeout> | undefined;

  const connect = () => {
    if (stopped) return;

    onStatus("connecting");
    socket = new WebSocket(WS_URL);

    socket.onopen = () => {
      onStatus("open");

      // Reset the backoff only after a stable connection. This preserves
      // exponential backoff when a server accepts and immediately closes.
      if (stableTimer) clearTimeout(stableTimer);
      stableTimer = setTimeout(() => {
        retry = 0;
      }, 5_000);

      void Promise.resolve(onReconnected?.()).catch(() => {
        // The next reconnect will attempt REST recovery again.
      });
    };

    socket.onmessage = (message) => {
      try {
        const payload: unknown = JSON.parse(message.data);

        if (isTelemetryUpdatedEvent(payload)) {
          onEvent(payload);
        }
      } catch {
        // Ignore malformed/non-JSON frames from an incompatible server.
      }
    };

    socket.onerror = () => {
      // onclose owns reconnect scheduling, so do not schedule twice.
      socket?.close();
    };

    socket.onclose = () => {
      onStatus("closed");

      if (stableTimer) clearTimeout(stableTimer);

      if (stopped) return;

      const baseDelay = Math.min(10_000, 500 * 2 ** retry);
      const jitter = Math.floor(Math.random() * 250);
      retry = Math.min(retry + 1, 5);
      reconnectTimer = setTimeout(connect, baseDelay + jitter);
    };
  };

  connect();

  return () => {
    stopped = true;
    if (reconnectTimer) clearTimeout(reconnectTimer);
    if (stableTimer) clearTimeout(stableTimer);
    socket?.close();
  };
}
~~~

The reconnect delay starts at roughly 500 ms, increases exponentially, and is
capped at roughly 10 seconds plus jitter. Close code 1013 is expected when a
slow client or application shutdown requires reconnection.

### React hook with race-safe REST recovery

The important detail is that both REST and WebSocket updates use functional
state updates with the timestamp-aware merge function. If a WebSocket event
arrives while fetchLatestReadings() is in flight, whichever update commits
first is merged with the other; an older payload cannot overwrite a newer one.

~~~tsx
import { useCallback, useEffect, useState } from "react";

export function useLiveReadings() {
  const [latest, setLatest] = useState<LatestByMeter>({});
  const [connectionStatus, setConnectionStatus] = useState<
    "connecting" | "open" | "closed"
  >("connecting");

  const recoverLatest = useCallback(async () => {
    const response = await fetchLatestReadings();

    // Merge instead of replacing: this is safe if a live event arrived
    // while the REST request was in flight.
    setLatest((current) => mergeLatestReadings(current, response.data));
  }, []);

  useEffect(() => {
    void recoverLatest();

    return subscribeToTelemetry(
      (event) => {
        setLatest((current) => mergeLatestReadings(current, event.data));
      },
      setConnectionStatus,
      recoverLatest,
    );
  }, [recoverLatest]);

  return {
    connectionStatus,
    latestReadings: Object.values(latest),
    latestByMeter: latest,
    recoverLatest,
  };
}
~~~

For historical synchronization, use the same pattern with
mergeHistoricalReadings:

~~~tsx
setHistory((current) =>
  mergeHistoricalReadings(current, response.data),
);
~~~

Never clear history before a REST recovery request completes unless the UI is
explicitly showing a loading state and then merges all received pages.

### Display unavailable analytical values

The backend intentionally returns null for unimplemented analytics. Render a
neutral unavailable marker rather than converting null to zero.

~~~tsx
function displayNumber(
  value: number | null,
  unit: string,
  digits = 2,
): string {
  return value === null ? "—" : value.toFixed(digits) + " " + unit;
}

displayNumber(summary.average_power_w, "W");
displayNumber(summary.total_cost_eur, "EUR");
displayNumber(summary.total_emissions_kg_co2e, "kg CO2e");
~~~

null currently means the corresponding tariff, cost, emissions, or anomaly
service has not produced a value. It does not mean zero.

## 5. Dashboard indicator semantics

The dashboard should distinguish energy quantities from instantaneous power and
from aggregate calculations:

| Indicator | Source/calculation | Interpretation |
| --- | --- | --- |
| Total energy consumption | EnergySummary.total_energy_kwh | Sum of energy_kwh for all observations selected by the query, in kWh. |
| Latest individual meter power | ProcessedReading.power_w from /meters/latest or a live event | Current/latest observed power for one meter, in W. |
| Combined latest meter power | Frontend sum of power_w across the selected latest-per-meter readings | Derived system snapshot, in W. It is not a backend summary field. Only sum meters whose latest state is available. |
| Average power per observed meter-time | EnergySummary.average_power_w | total_energy_kwh * 3,600,000 / sum(interval_seconds) over the selected observations. It is duration-weighted across observed meter intervals. |
| Highest individual meter power | EnergySummary.peak_power_w | Maximum single observed power_w; it is not the sum of all meters. |
| Solar generation | EnergySummary.total_solar_generation_kwh or summed solar_generation_kwh | Total solar generation represented by selected observations, in kWh. |

In particular, average_power_w and peak_power_w must not be presented as
aggregate system demand. average_power_w is an average over observed
meter-time, and peak_power_w is the highest individual meter observation.

## 6. Simulation-specific behavior

- ProcessedReading.timestamp comes from the CSV dataset, not the current
  wall-clock time.
- The frontend should use the simulated measurement timeline for REST
  historical queries and summaries, for example
  2026-01-01T00:00:00 through 2026-01-02T00:00:00.
- Current measurement timestamps do not include timezone information. Do not
  add Z to query values; timezone-aware filters are rejected.
- The simulator publishes faster than real measurement time. The default
  PUBLISH_INTERVAL controls how quickly dataset rows are replayed, while each
  row still represents its own dataset interval, currently 900 seconds.
- The current dataset contains 10 meters, 672 rows per meter, and 6,720 rows
  across 672 simulation cycles.
- Restarting the backend preserves telemetry in its configured database.
  WebSocket connections close with the process; reconnect and refresh the
  latest readings from REST.
- Restarting only the simulator and replaying the same dataset while the
  backend remains running sends the same (meter_id, timestamp) keys. The
  repository deduplicates them, so they do not create additional stored rows
  or duplicate WebSocket events.

## 7. Current limitations

- SQLite and PostgreSQL persistence are available through the async
  repositories and Alembic migrations.
- The backend must run as one FastAPI worker.
- MQTT processing and WebSocket fan-out do not coordinate across workers.
- There is no authentication or authorization yet.
- WebSocket events are not replayed after a disconnect.
- There is no WebSocket cursor, durable backlog, heartbeat, or event history.
- The processed-reading fields `tariff_band`, `estimated_cost_eur`, and
  `grid_emissions_kg_co2e` remain null because raw telemetry is authoritative.
  Summary cost and emissions are null by default until verified providers are
  configured. `anomaly`, `anomaly_type`, and `anomaly_count` remain null; the
  analysis API's Business Logic threshold alerts are separate from AI
  anomalies.
- The local CORS default allows http://localhost:5173 and
  http://127.0.0.1:5173. A remote frontend origin must be added to the backend
  CORS_ORIGINS setting.
- localhost refers to the machine running the browser. A frontend opened on
  another machine cannot use localhost:8000 to reach a backend running
  elsewhere; use the backend host's reachable address and configure CORS and
  firewall access accordingly.
- The local MQTT broker is bound to loopback by Docker Compose and is not a
  remote production broker configuration.

## 8. OpenAPI contract

The actual HTTP schema is exported to
[contracts/openapi.json](../contracts/openapi.json). It is generated from the
FastAPI application without entering the application lifespan, so no MQTT
broker is required:

~~~bash
.venv/bin/python -c \
  'import json; from app.main import app; print(json.dumps(app.openapi(), indent=2, sort_keys=True))' \
  > contracts/openapi.json
~~~

The generated document is OpenAPI 3.1.0 and includes the existing REST paths
plus `POST /api/v1/analysis` and its typed request, success, and error
schemas. WebSocket routes are not part of OpenAPI and remain documented in
this file and contracts/websocket.md.

## 9. Validation and contract risks

The following checks are used for this handoff:

~~~bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m py_compile \
  app/main.py app/mqtt/consumer.py \
  app/websocket/manager.py app/websocket/router.py \
  scripts/test_websocket.py
git diff --check
~~~

The backend regression suite covers REST route registration, manager
lifecycle, MQTT-to-WebSocket publication, duplicate handling, out-of-order
readings, slow-client isolation, reconnect-oriented cleanup, pending ingestion
shutdown, persistent analysis, and API validation.

The Docker acceptance replay produced 10 virtual meters, 672 simulation
cycles, 6,720 MQTT messages, and 6,720 stored readings at a paced publish
interval. The count survived a backend restart. Replaying all messages again
left the row count unchanged and emitted no duplicate WebSocket events. MQTT
QoS acknowledgement can precede database commit, so clients should confirm
completion using the persisted readings endpoint or database count.

Frontend integration risks to keep visible:

1. Authentication and authorization are not implemented. Do not expect 401 or
   403 from these routes.
2. The current source timezone is unknown. Preserve naive source timestamps
   and do not display them as UTC without verified context.
3. OpenAPI describes HTTP only; it does not describe the WebSocket event
   envelope.

See the concise [frontend analytics integration guide](frontend-analytics-integration.md)
for the supported analytical endpoints, response states, and limitations.

