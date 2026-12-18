# SmartEGrid Backend

Backend and IoT simulation infrastructure for SmartEGrid, an intelligent energy monitoring and management platform.

The project simulates virtual smart meters using a synthetic energy dataset, publishes telemetry through MQTT, and validates incoming measurements using Pydantic.

## Stage 3B demo and verification

SmartEGrid is an ECE Paris prototype. Daniela Minely Pozos Angel's business
logic turns interval readings into energy, grid costs, emissions, comparisons,
alerts and optimization advice. See [business rules](BUSINESS_LOGIC.md) and
[validation, API handoff and submission checklist](docs/stage-3b.md).

From the repository root with Python 3.14 and Docker running, use these commands
for a local demo. Skip environment creation if you already have one.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pip check
python -m pytest -q
python benchmark_business_logic.py
docker compose up -d mosquitto
python -m uvicorn app.main:app --workers 1
```

Open [the dashboard](http://127.0.0.1:8000/api/v1/dashboard) for the recorded
week. See [Swagger](http://127.0.0.1:8000/docs) for requests and schemas.
For live data, activate the environment in another terminal, run
`PUBLISH_INTERVAL=0.1 python -m simulator.main`, choose Live MQTT and refresh.
No credentials or environment variables are required locally. Run
`python demo_reports.py` or `python demo_async_reports.py` to write local
reports under `generated_reports/`. Tests and benchmarks run without Docker.

## Current Features

- MQTT communication using Eclipse Mosquitto.
- Docker-based development infrastructure.
- CSV-based energy data simulation.
- Automatic discovery of virtual smart meters.
- Accelerated chronological dataset replay.
- MQTT QoS 1 message delivery.
- Structured telemetry validation with Pydantic.
- Invalid message rejection and application logging.
- Configurable simulation speed.
- FastAPI REST endpoints for meters, readings, and energy summaries.
- In-memory telemetry storage with duplicate protection.
- Real-time telemetry events over WebSocket.

## Architecture

```text
Energy Dataset (CSV)
        |
        v
    DataLoader
        |
        v
  Virtual Smart Meters
        |
        v
   MQTT Publisher
        |
        v
  Mosquitto Broker
        |
        v
  FastAPI MQTT Consumer
        |
        v
  TelemetryService
     |
     +---------> In-memory repository
     |
     +---------> ConnectionManager
                       |
                       v
                WebSocket clients
     |
     v
 REST endpoints
```

## Project Structure

```text
smartegrid-backend/
├── app/
│   ├── mqtt/
│   │   ├── consumer.py
│   │   └── subscriber.py
│   ├── services/
│   ├── repositories/
│   ├── websocket/
│   │   ├── manager.py
│   │   └── router.py
│   └── schemas/
├── simulator/
│   ├── data_loader.py
│   ├── meter.py
│   ├── publisher.py
│   └── main.py
├── data/
│   └── energy_readings_7d.csv
├── mosquitto/
│   └── mosquitto.conf
├── scripts/
│   └── test_websocket.py
├── docker-compose.yml
├── requirements.txt
├── .gitignore
└── README.md
```

## Technology Stack

| Technology        | Purpose                   |
| ----------------- | ------------------------- |
| Python            | Backend and simulation    |
| Eclipse Mosquitto | MQTT message broker       |
| Paho MQTT         | MQTT client               |
| Pandas            | Dataset processing        |
| Pydantic          | Telemetry validation      |
| Docker Compose    | Infrastructure management |

## Prerequisites

- Python 3.14 (tested on 3.14.8).
- Docker and Docker Compose.
- Git.

Make sure Docker Desktop or the Docker Engine is running before starting the project.

Verify the installations:

```bash
python3 --version
docker --version
docker compose version
git --version
```

## Installation

### 1. Clone the repository

```bash
git clone -b feature/business-logic https://github.com/julesbw/smartegrid-backend.git
cd smartegrid-backend
```

### 2. Create or activate the virtual environment

```bash
python3 -m venv .venv
```

If `.venv` already exists, skip the creation command.

Activate the environment on macOS or Linux:

```bash
source .venv/bin/activate
```

On Windows (PowerShell):

```powershell
.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```bash
python -m pip install -r requirements.txt
```

### 4. Verify the dataset

Make sure the following file exists:

```text
data/energy_readings_7d.csv
```

The dataset originates from the SmartEGrid data team's repository:

https://github.com/Ayeesha002/smartegrid-data

If the dataset is missing, copy it from that repository's
`reference_data` directory into the local `data` directory.

Test the dataset loader:

```bash
python -m simulator.data_loader
```

Expected output:

```text
[DataLoader] Loaded 6720 readings
[DataLoader] Found 10 meters
```

## Running the Project

All commands must be executed from the root directory of the repository.

### Step 1: Start the MQTT broker

```bash
docker compose up -d mosquitto
```

Verify the container status:

```bash
docker compose ps
```

To inspect the broker logs:

```bash
docker compose logs -f mosquitto
```

The MQTT broker is available at:

```text
127.0.0.1:1883
```

### Step 2: Start the FastAPI backend

Open a terminal and activate the virtual environment.

```bash
source .venv/bin/activate
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Expected output:

```text
INFO | MQTT consumer started
```

Keep this terminal running.

The backend owns the MQTT consumer, REST API, and WebSocket endpoint. Use one
worker because the current telemetry repository and connection manager are
in-memory.

### Step 3: Connect a WebSocket client

Open another terminal and run:

```bash
source .venv/bin/activate
python scripts/test_websocket.py
```

The client connects to `ws://localhost:8000/ws/live` and prints each JSON
event. It is intentionally a single-connection diagnostic utility; a
frontend should implement automatic reconnection.

### Step 4: Start the simulator

Open another terminal and activate the virtual environment.

```bash
source .venv/bin/activate
python -m simulator.main
```

On Windows, use the PowerShell activation command
provided in the installation section instead.

Expected output:

```text
SmartEGrid IoT Simulator

[DataLoader] Loaded 6720 readings
[DataLoader] Found 10 meters
[Simulator] Initialized 10 meters
[MQTT] Connected to broker
[Simulator] Publish interval: 5.0 seconds
[Simulator] Starting simulation

Simulation cycle: 1

[M001] 2026-01-01T00:00:00 | 314.47 W
[M002] 2026-01-01T00:00:00 | 297.99 W
...
```

If the standalone validation subscriber is running, it displays validated
telemetry messages:

```text
INFO | [VALID] M001 | 2026-01-01T00:00:00
INFO | [VALID] M002 | 2026-01-01T00:00:00
...
```

When the simulator publishes valid readings, the backend stores them and the
WebSocket client prints `telemetry.updated` events.

The standalone validation subscriber remains available for MQTT-only
diagnostics:

```bash
python -m app.mqtt.subscriber
```

## Simulation Behavior

The simulator automatically creates one virtual meter
for each unique meter identifier in the dataset.

The current dataset contains:

| Property                     | Value                    |
| ---------------------------- | ------------------------ |
| Virtual meters               | 10                       |
| Total readings               | 6,720                    |
| Readings per meter           | 672                      |
| Measurement interval         | 15 minutes               |
| Simulated duration           | 7 days                   |
| Default publishing interval  | 5 seconds                |
| Default acceleration factor  | 180x                     |
| Nominal full replay duration | Approximately 56 minutes |

During each simulation cycle, every virtual meter
publishes one telemetry message.

The simulator preserves the original chronological order
and stops automatically when the dataset is exhausted.

## Configuration

The following environment variables can be used to
configure the MQTT clients and simulator:

| Variable         | Default   | Description                       |
| ---------------- | --------- | --------------------------------- |
| MQTT_HOST        | 127.0.0.1 | MQTT broker host                  |
| MQTT_PORT        | 1883      | MQTT broker port                  |
| PUBLISH_INTERVAL | 5         | Seconds between simulation cycles |

### Example: accelerated simulation

macOS or Linux:

```bash
PUBLISH_INTERVAL=1 python -m simulator.main
```

Windows PowerShell:

```powershell
$env:PUBLISH_INTERVAL="1"
python -m simulator.main
```

The publishing interval controls the speed of the
simulation, not the energy measurement interval.

Each dataset reading still represents 900 seconds
of energy consumption.

## MQTT Communication

### Telemetry topic

```text
smartegrid/meters/<meter_id>/telemetry
```

Example:

```text
smartegrid/meters/M001/telemetry
```

The subscriber listens to all virtual meters through:

```text
smartegrid/meters/+/telemetry
```

Messages are published using MQTT QoS 1.

### Example telemetry payload

```json
{
  "schema_version": "1.0",
  "meter_id": "M001",
  "building_id": "B001",
  "timestamp": "2026-01-01T00:00:00",
  "published_at": "2026-12-11T23:10:53.958915+00:00",
  "interval_seconds": 900,
  "voltage_v": 224.94,
  "current_a": 1.515,
  "power_factor": 0.923,
  "power_w": 314.47,
  "energy_kwh": 0.07862,
  "occupancy": 1,
  "temperature_c": 5.82,
  "solar_generation_kwh": 0.0,
  "battery_charge_kwh": 0.0,
  "battery_discharge_kwh": 0.0,
  "battery_soc_kwh": 0.0,
  "grid_import_kwh": 0.07862,
  "grid_export_kwh": 0.0
}
```

The `timestamp` field represents the original
measurement time.

The `published_at` field represents the actual time
when the simulator generated the outgoing message.

## Data Validation

Incoming telemetry is validated using Pydantic before
further processing.

Validation includes:

- Required fields.
- Data types.
- Supported schema version.
- Numerical constraints.
- Power factor range.
- Rejection of NaN and infinite values.
- Consistency between the MQTT topic and meter ID.
- Rejection of unexpected fields.

Invalid messages are logged and rejected without
interrupting the subscriber.

### Test invalid telemetry

With the subscriber running, execute:

```bash
docker compose exec mosquitto mosquitto_pub -h localhost -t "smartegrid/meters/M001/telemetry" -m '{"meter_id":"M001","voltage_v":-230}'
```

The subscriber should report a validation error
and continue processing subsequent messages.

## WebSocket Live Telemetry

The live endpoint is:

```text
ws://localhost:8000/ws/live
```

The backend currently publishes `telemetry.updated` events. Each event has
this envelope:

```json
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
```

The contract permits one or more processed readings in `data`; the current
MQTT pipeline publishes one reading per event. Duplicate readings, invalid
readings, and timezone-aware measurement timestamps are not published.

Each connected client has an independent bounded outbound queue with a
maximum of 256 events. Broadcasting uses non-blocking queue insertion, so a
slow client cannot block MQTT ingestion or other clients. A client whose
queue overflows, or whose send takes more than 10 seconds, is closed with
WebSocket code `1013` and should reconnect.

WebSocket delivery is not a durable event log. After connecting or
reconnecting, the frontend must retrieve the latest state from:

```text
GET http://localhost:8000/api/v1/meters/latest
```

It can use the historical readings endpoint for a time range when required.
The frontend must merge each incoming reading independently by `meter_id`;
it must not replace the complete meter state with the contents of every
event. It must also ignore a reading when its timestamp is older than the
newer reading already stored for that meter.

## Stopping the Project

Stop the backend, simulator, and optional standalone subscriber using:

```text
Ctrl + C
```

Then stop the Docker infrastructure:

```bash
docker compose down
```

## Troubleshooting

### MQTT connection refused

Verify that Docker is running and that Mosquitto
has started:

```bash
docker compose ps
docker compose logs mosquitto
```

Ensure that port 1883 is available and that the
broker configuration file is not empty.

### Dataset not found

Verify that the dataset exists at:

```text
data/energy_readings_7d.csv
```

### Python module not found

Make sure the virtual environment is activated,
the dependencies are installed, and the command
is executed from the repository root.

### Docker volume mounting error

Verify that the Docker Compose file is located
at the root of the repository and that
`mosquitto/mosquitto.conf` is a regular file.

## Development Roadmap

- [x] Development environment
- [x] Docker and Mosquitto infrastructure
- [x] MQTT publisher and subscriber
- [x] Dataset loader
- [x] Virtual smart meters
- [x] Multi-meter simulation
- [x] Pydantic telemetry validation
- [x] FastAPI REST endpoints
- [x] Real-time WebSocket communication
- [x] Automated unit and integration-oriented tests
- [ ] PostgreSQL integration
- [ ] SQLAlchemy models
- [ ] Alembic database migrations
- [ ] Persistent telemetry storage
- [ ] Interactive virtual meters
- [ ] AI integration

## Security

The current MQTT broker allows anonymous connections
for local development purposes.

The broker must not be exposed to public networks
without authentication, authorization, access controls,
and encrypted communication.

## Current Development Status

The MQTT simulation, telemetry validation pipeline,
REST API, and initial real-time WebSocket integration
are operational.

Telemetry is currently stored in memory and is lost when
the single backend worker stops. WebSocket events are not
replayed after disconnection. Stage 3B analytics are served separately at
`/api/v1/analysis`. Authentication, authorization, external notifications
and multi-worker coordination remain open.

This project is under active development.
