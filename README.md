# SmartEGrid Backend

Backend and IoT simulation infrastructure for SmartEGrid, an intelligent energy monitoring and management platform.

The project simulates virtual smart meters using a synthetic energy dataset, publishes telemetry through MQTT, and validates incoming measurements using Pydantic.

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
   MQTT Subscriber
        |
        v
 Pydantic Validation
```

## Project Structure

```text
smartegrid-backend/
├── app/
│   ├── mqtt/
│   │   └── subscriber.py
│   └── schemas/
│       └── telemetry.py
├── simulator/
│   ├── data_loader.py
│   ├── meter.py
│   ├── publisher.py
│   └── main.py
├── data/
│   └── energy_readings_7d.csv
├── mosquitto/
│   └── mosquitto.conf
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

- Python 3.10 or later.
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
git clone <https://github.com/julesbw/smartegrid-backend>
cd smartegrid-backend
```

### 2. Create a virtual environment

```bash
python3 -m venv .venv
```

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
python -m pip install --upgrade pip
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

### Step 2: Start the MQTT subscriber

Open a terminal and activate the virtual environment.

```bash
source .venv/bin/activate
python -m app.mqtt.subscriber
```

Expected output:

```text
INFO | Connected to MQTT broker
INFO | Listening to smartegrid/meters/+/telemetry
```

Keep this terminal running.

### Step 3: Start the simulator

Open a second terminal and activate the virtual environment.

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

The subscriber should simultaneously display validated
telemetry messages:

```text
INFO | [VALID] M001 | 2026-01-01T00:00:00
INFO | [VALID] M002 | 2026-01-01T00:00:00
...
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

## Stopping the Project

Stop the simulator and subscriber using:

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
- [ ] PostgreSQL integration
- [ ] SQLAlchemy models
- [ ] Alembic database migrations
- [ ] Persistent telemetry storage
- [ ] FastAPI REST endpoints
- [ ] Real-time WebSocket communication
- [ ] Interactive virtual meters
- [ ] AI integration
- [ ] Automated testing

## Security

The current MQTT broker allows anonymous connections
for local development purposes.

The broker must not be exposed to public networks
without authentication, authorization, access controls,
and encrypted communication.

## Current Development Status

The MQTT simulation and telemetry validation pipeline
is operational.

Database persistence, HTTP API endpoints, and real-time
frontend integration are currently pending.

This project is under active development.
