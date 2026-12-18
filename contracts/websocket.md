# WebSocket Integration Contract

Version: 1.0.0

## Endpoint

ws://localhost:8000/ws/live

## Message Format

All server events use the following envelope:

```json
{
"type": "event.name",
"version": "1.0",
"data": []
}
```

Telemetry timestamps currently preserve the source's naive measurement
representation. The backend does not silently assign UTC to historical
measurements; an explicit timezone policy is still pending.

## Event Types

| Event             | Status      | Description                  |
| ----------------- | ----------- | ---------------------------- |
| telemetry.updated | Implemented | New processed meter readings |

The other event types are reserved for future service integrations and are
not currently emitted by the backend.

## Telemetry Event

```json
{
"type": "telemetry.updated",
"version": "1.0",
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
}
]
}
```

The `data` array contains one or more valid `ProcessedReading` objects. The
current MQTT ingestion path emits one object per event.

`interval_seconds` is additive to the existing `ProcessedReading` shape and
is copied from the persisted source record. It describes the measurement
duration in seconds; clients must not infer it from timestamp spacing. The
envelope keys and version remain unchanged, so consumers that do not use this
field may ignore it.

## Multi-device Support

Telemetry events may contain one or multiple meter readings.

The frontend must update readings independently by meter_id.

Receiving a reading from one meter must not remove
the latest readings of other meters.

Devices are not required to publish simultaneously.

## Connection Management

The endpoint is server-to-client telemetry delivery. Client messages are not
used by the current implementation.

Each client has an independent bounded asynchronous queue with a maximum of
256 events. Broadcasts use non-blocking insertion, preserving event order
within a client queue and preventing one slow client from blocking MQTT
ingestion or other clients.

The sender applies a 10-second send timeout. A client is disconnected with
WebSocket close code `1013` when its queue overflows or a send times out.
The manager also closes all active queues during application shutdown.

The frontend must support automatic reconnection.

After reconnecting, the frontend should retrieve the
latest available readings through the REST API.

WebSocket delivery is not replayed. Events missed while disconnected must be
recovered through REST endpoints, especially `GET /api/v1/meters/latest` and
`GET /api/v1/readings`.

## Missing Values

The telemetry projection keeps `tariff_band`, `estimated_cost_eur`,
`grid_emissions_kg_co2e`, `anomaly`, and `anomaly_type` null. Business Logic
threshold alerts and AI findings/alerts are returned separately through the
analysis REST endpoint; they are not added to this event.

## Security

Authentication and authorization are not implemented. Keep the prototype on
a private development network.

## Frontend State Rules

The frontend must merge readings independently by `meter_id`. A reading for
one meter must not replace the complete state of every other meter. When an
incoming reading has an older `timestamp` than the current reading for the
same meter, the frontend must ignore it.

## Current Limitations

- Raw telemetry is persisted in the configured SQLite or PostgreSQL database
  and survives backend restart. WebSocket connections and missed events are
  not persisted or replayed.
- The application must run with one FastAPI worker.
- There is no event replay, cursor, or durable WebSocket backlog.
- Authentication and authorization are not implemented.
- Cost and emissions remain unavailable by default without verified context;
  telemetry anomaly fields remain null because analysis is exposed separately.

## Implementation Status

The `telemetry.updated` event is implemented and published after a valid
reading is committed successfully. Duplicate readings are ignored. MQTT QoS
acknowledgement can precede that database commit.

Additional event payloads will be defined with the
corresponding service owners.
