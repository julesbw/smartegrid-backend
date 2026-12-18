# SmartEGrid Integration Contracts

Version: 1.0.0-draft

## Purpose

This directory defines the communication interfaces between
the SmartEGrid backend, frontend, data pipeline, and
analytical services.

## Architecture

- MQTT: Device-to-backend communication.
- REST API: Historical queries, aggregated metrics,
  configuration, and management operations.
- WebSockets: Real-time telemetry and notifications.
- PostgreSQL: Central persistent data storage.
- Python modules: Internal analytical services.

## General Conventions

- Data format: JSON.
- Field naming: snake_case.
- API prefix: /api/v1.
- WebSocket endpoint: /ws/live.
- Datetime format: ISO 8601.
- Target timezone: UTC (dataset timezone pending confirmation).
- Current historical measurement and query timestamps are naive; no timezone
  is assigned until the source timezone policy is confirmed.
- Power: watts (W).
- Energy: kilowatt-hours (kWh).
- Voltage: volts (V).
- Current: amperes (A).
- Currency: euros (EUR).
- Carbon emissions: kilograms of CO2 equivalent.
- Measurement intervals: seconds.
- Meter identifiers: strings.

## Missing Values

Unavailable or unprocessed values must be represented
as null rather than artificial zero values.

## Anomaly Status

- 0: Evaluated and classified as normal.
- 1: Anomaly detected.
- null: Not evaluated or insufficient historical data.

## Compatibility

Internal implementations may change without modifying
the agreed public interfaces.

Breaking changes must be discussed with the affected
teams and reflected in the contract version.

## Contract Documents

- rest-api.md
- websocket.md
- service-interfaces.md

## Status

This contract is currently a draft pending cross-team
validation.
