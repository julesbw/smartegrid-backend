# WebSocket Integration Contract

Version: 1.0.0-draft

## Endpoint

ws://localhost:8000/ws/live

## Message Format

All server events use the following envelope:

{
"type": "event.name",
"version": "1.0",
"data": {}
}

## Event Types

| Event                  | Description                  |
| ---------------------- | ---------------------------- |
| telemetry.updated      | New processed meter readings |
| anomaly.detected       | Detected energy anomalies    |
| alert.created          | New system alerts            |
| recommendation.created | New recommendations          |
| meter.status_changed   | Meter connectivity changes   |

## Telemetry Event

{
"type": "telemetry.updated",
"version": "1.0",
"data": [
{
"meter_id": "M001",
"building_type": "Home",
"timestamp": "2026-01-01T00:00:00",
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

## Multi-device Support

Telemetry events may contain one or multiple meter readings.

The frontend must update readings independently by meter_id.

Receiving a reading from one meter must not remove
the latest readings of other meters.

Devices are not required to publish simultaneously.

## Connection Management

The frontend should support automatic reconnection.

After reconnecting, the frontend should retrieve the
latest available readings through the REST API.

## Missing Values

Analytical fields may contain null when their
corresponding services have not produced a result.

## Security

Authentication and authorization requirements will
be defined with the security team.

## Implementation Status

The telemetry event is the initial integration target.

Additional event payloads will be defined with the
corresponding service owners.
