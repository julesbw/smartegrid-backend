#!/usr/bin/env python3
"""Build the immutable six-day SQLite demonstration template.

The source CSV contains naive measurement timestamps but no publisher instant.
The builder therefore assigns deterministic UTC publisher timestamps solely to
populate the required persistence field. Measurement timestamps and telemetry
values are copied from the source dataset without timezone conversion.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
DEFAULT_DATASET = REPO_ROOT / "data" / "energy_readings_7d.csv"
DEFAULT_METADATA = REPO_ROOT / "data" / "building_metadata.csv"
DEFAULT_OUTPUT = REPO_ROOT / "data" / "demo_template.db"
DEFAULT_CHECKSUM = REPO_ROOT / "data" / "demo_template.db.sha256"
PRELOAD_START = datetime(2026, 1, 1)
PRELOAD_END = datetime(2026, 1, 7)
SOURCE_INTERVAL_SECONDS = 900
PUBLISHED_AT_BASE = datetime(2026, 1, 1, tzinfo=timezone.utc)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Recreate the six-day SmartEGrid SQLite demo template."
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--metadata", type=Path, default=DEFAULT_METADATA)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--checksum", type=Path, default=DEFAULT_CHECKSUM)
    parser.add_argument(
        "--force",
        action="store_true",
        help="replace the selected output and checksum; never use this on the active demo database",
    )
    return parser.parse_args()


def load_source(path: Path) -> list[dict[str, object]]:
    required = {
        "timestamp",
        "meter_id",
        "building_id",
        "voltage_v",
        "current_a",
        "power_factor",
        "power_w",
        "energy_kwh",
        "occupancy",
        "temperature_c",
        "solar_generation_kwh",
        "battery_charge_kwh",
        "battery_discharge_kwh",
        "battery_soc_kwh",
        "grid_import_kwh",
        "grid_export_kwh",
    }
    readings: list[dict[str, object]] = []
    with path.open(newline="", encoding="utf-8-sig") as source:
        reader = csv.DictReader(source)
        missing = required.difference(reader.fieldnames or ())
        if missing:
            raise ValueError(f"Dataset is missing columns: {', '.join(sorted(missing))}")
        for line_number, row in enumerate(reader, start=2):
            timestamp = datetime.fromisoformat(row["timestamp"])
            if PRELOAD_START <= timestamp < PRELOAD_END:
                readings.append(
                    {
                        "timestamp": timestamp,
                        "meter_id": row["meter_id"].strip(),
                        "building_id": row["building_id"].strip(),
                        "voltage_v": float(row["voltage_v"]),
                        "current_a": float(row["current_a"]),
                        "power_factor": float(row["power_factor"]),
                        "power_w": float(row["power_w"]),
                        "energy_kwh": float(row["energy_kwh"]),
                        "occupancy": int(row["occupancy"]),
                        "temperature_c": float(row["temperature_c"]),
                        "solar_generation_kwh": float(row["solar_generation_kwh"]),
                        "battery_charge_kwh": float(row["battery_charge_kwh"]),
                        "battery_discharge_kwh": float(row["battery_discharge_kwh"]),
                        "battery_soc_kwh": float(row["battery_soc_kwh"]),
                        "grid_import_kwh": float(row["grid_import_kwh"]),
                        "grid_export_kwh": float(row["grid_export_kwh"]),
                    }
                )
            elif timestamp < PRELOAD_START or timestamp >= PRELOAD_END:
                continue
            else:
                raise ValueError(f"invalid timestamp on CSV line {line_number}")
    return readings


def validate_source(readings: list[dict[str, object]]) -> None:
    expected_meters = [f"M{index:03d}" for index in range(1, 11)]
    by_meter: dict[str, list[datetime]] = {meter: [] for meter in expected_meters}
    for reading in readings:
        meter_id = str(reading["meter_id"])
        if meter_id not in by_meter:
            raise ValueError(f"unexpected meter in dataset: {meter_id}")
        by_meter[meter_id].append(reading["timestamp"])  # type: ignore[arg-type]
    if len(readings) != 5760:
        raise ValueError(f"expected 5760 preload readings, got {len(readings)}")
    for meter_id, timestamps in by_meter.items():
        if len(timestamps) != 576:
            raise ValueError(f"expected 576 readings for {meter_id}, got {len(timestamps)}")
        ordered = sorted(timestamps)
        if len(set(ordered)) != len(ordered):
            raise ValueError(f"duplicate measurement timestamp for {meter_id}")
        if any(
            (later - earlier).total_seconds() != SOURCE_INTERVAL_SECONDS
            for earlier, later in zip(ordered, ordered[1:])
        ):
            raise ValueError(f"{meter_id} does not have uniform 900-second source spacing")


async def build_database(
    output: Path,
    metadata: Path,
    readings: list[dict[str, object]],
) -> None:
    from app.db.engine import create_database, require_migrated_schema
    from app.db.metadata import initialize_meter_metadata
    from app.db.models import TelemetryRecord
    from app.schemas.telemetry import TelemetryReading

    database = create_database(f"sqlite+aiosqlite:///{output}")
    try:
        await require_migrated_schema(database)
        await initialize_meter_metadata(database.sessions, metadata)
        validated: list[TelemetryRecord] = []
        for index, source in enumerate(
            sorted(readings, key=lambda item: (item["timestamp"], item["meter_id"]))
        ):
            reading = TelemetryReading(
                schema_version="1.0",
                meter_id=str(source["meter_id"]),
                building_id=str(source["building_id"]),
                timestamp=source["timestamp"],  # type: ignore[arg-type]
                published_at=PUBLISHED_AT_BASE + timedelta(microseconds=index),
                interval_seconds=SOURCE_INTERVAL_SECONDS,
                voltage_v=source["voltage_v"],  # type: ignore[arg-type]
                current_a=source["current_a"],  # type: ignore[arg-type]
                power_factor=source["power_factor"],  # type: ignore[arg-type]
                power_w=source["power_w"],  # type: ignore[arg-type]
                energy_kwh=source["energy_kwh"],  # type: ignore[arg-type]
                occupancy=source["occupancy"],  # type: ignore[arg-type]
                temperature_c=source["temperature_c"],  # type: ignore[arg-type]
                solar_generation_kwh=source["solar_generation_kwh"],  # type: ignore[arg-type]
                battery_charge_kwh=source["battery_charge_kwh"],  # type: ignore[arg-type]
                battery_discharge_kwh=source["battery_discharge_kwh"],  # type: ignore[arg-type]
                battery_soc_kwh=source["battery_soc_kwh"],  # type: ignore[arg-type]
                grid_import_kwh=source["grid_import_kwh"],  # type: ignore[arg-type]
                grid_export_kwh=source["grid_export_kwh"],  # type: ignore[arg-type]
            )
            validated.append(TelemetryRecord(**reading.model_dump()))
        async with database.sessions() as session:
            async with session.begin():
                session.add_all(validated)
    finally:
        await database.dispose()


def migrate_empty_database(output: Path) -> None:
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{output}"
    from alembic import command
    from alembic.config import Config

    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(REPO_ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{output}")
    command.upgrade(config, "head")


def verify_output(path: Path) -> None:
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_keys = connection.execute("PRAGMA foreign_key_check").fetchall()
        count = connection.execute("SELECT COUNT(*) FROM telemetry_readings").fetchone()[0]
        meters = connection.execute("SELECT COUNT(*) FROM meters").fetchone()[0]
        per_meter = connection.execute(
            "SELECT meter_id, COUNT(*) FROM telemetry_readings GROUP BY meter_id ORDER BY meter_id"
        ).fetchall()
    finally:
        connection.close()
    if integrity != "ok" or foreign_keys:
        raise RuntimeError(f"database integrity failure: {integrity}, {foreign_keys}")
    if count != 5760 or meters != 10 or any(item[1] != 576 for item in per_meter):
        raise RuntimeError(f"unexpected template shape: {count} readings, {meters} meters, {per_meter}")


def checksum(path: Path, checksum_path: Path) -> None:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    temporary = checksum_path.with_name(f".{checksum_path.name}.tmp")
    temporary.write_text(f"{digest}  {path.name}\n", encoding="utf-8")
    os.replace(temporary, checksum_path)


def main() -> int:
    args = parse_args()
    dataset = args.dataset.resolve()
    metadata = args.metadata.resolve()
    output = args.output.resolve()
    checksum_path = args.checksum.resolve()
    if output.exists() and not args.force:
        raise SystemExit(f"refusing to overwrite existing template: {output}; use --force explicitly")
    if not dataset.is_file() or not metadata.is_file():
        raise SystemExit("dataset and metadata files must exist")
    output.parent.mkdir(parents=True, exist_ok=True)
    checksum_path.parent.mkdir(parents=True, exist_ok=True)
    readings = load_source(dataset)
    validate_source(readings)
    temporary = output.with_name(f".{output.name}.tmp")
    if temporary.exists():
        temporary.unlink()
    try:
        migrate_empty_database(temporary)
        asyncio.run(build_database(temporary, metadata, readings))
        verify_output(temporary)
        os.chmod(temporary, 0o444)
        os.replace(temporary, output)
        checksum(output, checksum_path)
    finally:
        if temporary.exists():
            temporary.unlink()
    print(f"created immutable template: {output} (5760 readings, 10 meters)")
    print(f"checksum: {checksum_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
