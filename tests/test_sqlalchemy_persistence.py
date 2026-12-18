import asyncio
import csv
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from sqlalchemy.exc import IntegrityError

from app.core.config import BUILDING_METADATA_PATH
from app.db.engine import create_database
from app.db.metadata import initialize_meter_metadata
from app.db.models import TelemetryRecord
from app.mqtt.consumer import MQTTConsumer
import app.main as main_module
from app.repositories.telemetry_repository import InMemoryTelemetryRepository
from app.repositories.sqlalchemy_meter_repository import SQLAlchemyMeterRepository
from app.repositories.sqlalchemy_telemetry_repository import (
    SQLAlchemyTelemetryRepository,
)
from app.schemas.events import TelemetryUpdatedEvent
from app.services.telemetry_service import TelemetryService
from app.websocket.manager import ConnectionManager
from tests.test_telemetry_repository import create_reading


ROOT = Path(__file__).resolve().parents[1]


def run_migration(database_url: str, *arguments: str) -> None:
    environment = os.environ.copy()
    environment["DATABASE_URL"] = database_url
    subprocess.run(
        [sys.executable, "-m", "alembic", *arguments],
        cwd=ROOT,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )


class TestSQLAlchemyPersistence(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp_directory = tempfile.TemporaryDirectory(
            prefix="smartegrid-persistence-"
        )
        self.database_path = Path(self.temp_directory.name) / "test.db"
        self.database_url = f"sqlite+aiosqlite:///{self.database_path}"
        run_migration(self.database_url, "upgrade", "head")
        self.database = create_database(self.database_url)
        self.meter_repository = SQLAlchemyMeterRepository(self.database.sessions)
        self.telemetry_repository = SQLAlchemyTelemetryRepository(
            self.database.sessions
        )
        self.assertEqual(
            await initialize_meter_metadata(
                self.database.sessions, BUILDING_METADATA_PATH
            ),
            10,
        )

    async def asyncTearDown(self):
        await self.database.dispose()
        self.temp_directory.cleanup()

    async def test_complete_raw_round_trip_and_utc_timestamp_semantics(self):
        reading = create_reading(timestamp="2026-04-01T10:00:00")
        reading.interval_seconds = 3600
        reading.published_at = datetime(
            2026, 4, 1, 12, 0, tzinfo=timezone(timedelta(hours=2))
        )
        reading.occupancy = 7
        reading.temperature_c = -2.25
        reading.solar_generation_kwh = 0.41
        reading.battery_charge_kwh = 0.12
        reading.battery_discharge_kwh = 0.08
        reading.battery_soc_kwh = 4.5
        reading.grid_import_kwh = 0.7
        reading.grid_export_kwh = 0.03

        self.assertTrue(await self.telemetry_repository.save(reading))
        stored = await self.telemetry_repository.get_latest("M001")
        expected = reading.model_copy(
            update={
                "published_at": datetime(2026, 4, 1, 10, 0, tzinfo=timezone.utc)
            }
        )
        self.assertEqual(stored, expected)
        self.assertEqual(stored.interval_seconds, 3600)
        self.assertEqual(stored.temperature_c, -2.25)
        self.assertEqual(stored.published_at.utcoffset(), timedelta(0))

        async with self.database.sessions() as session:
            record = await session.get(TelemetryRecord, 1)
            self.assertEqual(record.ingested_at.utcoffset(), timedelta(0))

    async def test_duplicate_prevention_is_atomic_under_concurrent_inserts(self):
        reading = create_reading()
        results = await asyncio.gather(
            *(self.telemetry_repository.save(reading) for _ in range(8))
        )

        self.assertEqual(sum(results), 1)
        self.assertTrue(
            await self.telemetry_repository.exists(
                reading.meter_id, reading.timestamp
            )
        )
        self.assertEqual(await self.telemetry_repository.count(), 1)

    async def test_other_integrity_errors_propagate_and_rollback(self):
        wrong_building = create_reading()
        wrong_building.building_id = "B999"

        with self.assertRaises(IntegrityError):
            await self.telemetry_repository.save(wrong_building)
        self.assertEqual(await self.telemetry_repository.count(), 0)

        invalid_factor = create_reading()
        invalid_factor.power_factor = 1.1
        with self.assertRaises(IntegrityError):
            async with self.database.sessions() as session:
                async with session.begin():
                    session.add(TelemetryRecord(**invalid_factor.model_dump()))
        self.assertEqual(await self.telemetry_repository.count(), 0)

        aware_timestamp = create_reading()
        aware_timestamp.timestamp = datetime(2026, 1, 1, tzinfo=timezone.utc)
        with self.assertRaisesRegex(ValueError, "Timezone-aware measurement"):
            await self.telemetry_repository.save(aware_timestamp)

        invalid_factor = create_reading()
        invalid_factor.power_factor = 1.1
        with self.assertRaises(IntegrityError):
            async with self.database.sessions() as session:
                async with session.begin():
                    session.add(TelemetryRecord(**invalid_factor.model_dump()))
        self.assertEqual(await self.telemetry_repository.count(), 0)

        aware_timestamp = create_reading()
        aware_timestamp.timestamp = datetime(2026, 1, 1, tzinfo=timezone.utc)
        with self.assertRaisesRegex(ValueError, "Timezone-aware measurement"):
            await self.telemetry_repository.save(aware_timestamp)

        invalid_interval = create_reading()
        invalid_interval.interval_seconds = 0
        with self.assertRaises(IntegrityError):
            async with self.database.sessions() as session:
                async with session.begin():
                    session.add(TelemetryRecord(**invalid_interval.model_dump()))
        self.assertEqual(await self.telemetry_repository.count(), 0)

    async def test_metadata_import_is_idempotent_and_conflicts_are_rejected(self):
        self.assertEqual(
            await initialize_meter_metadata(
                self.database.sessions, BUILDING_METADATA_PATH
            ),
            0,
        )
        meters = await self.meter_repository.get_all()
        self.assertEqual(len(meters), 10)
        self.assertEqual(meters[0].meter_id, "M001")
        self.assertEqual(meters[0].building_type, "Home")

        with BUILDING_METADATA_PATH.open(newline="") as source:
            rows = list(csv.DictReader(source))
        rows[0]["building_id"] = "CONFLICT"
        conflict_csv = Path(self.temp_directory.name) / "conflict.csv"
        with conflict_csv.open("w", newline="") as destination:
            writer = csv.DictWriter(destination, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)

        with self.assertRaisesRegex(ValueError, "Conflicting metadata for meter M001"):
            await initialize_meter_metadata(self.database.sessions, conflict_csv)

    async def test_half_open_ranges_pagination_ordering_and_latest(self):
        records = [
            create_reading(meter_id="M002", timestamp="2026-01-01T00:15:00"),
            create_reading(meter_id="M001", timestamp="2026-01-01T00:30:00"),
            create_reading(meter_id="M001", timestamp="2026-01-01T00:00:00"),
            create_reading(meter_id="M001", timestamp="2026-01-01T00:15:00"),
        ]
        for reading in records:
            await self.telemetry_repository.save(reading)

        middle = await self.telemetry_repository.get_readings(
            start=datetime(2026, 1, 1, 0, 15),
            end=datetime(2026, 1, 1, 0, 30),
        )
        self.assertEqual([item.meter_id for item in middle], ["M001", "M002"])
        self.assertEqual(
            await self.telemetry_repository.count(start=middle[0].timestamp), 3
        )

        page = await self.telemetry_repository.get_readings(limit=2, offset=1)
        self.assertEqual(
            [(item.timestamp.minute, item.meter_id) for item in page],
            [(15, "M001"), (15, "M002")],
        )
        self.assertEqual(
            (await self.telemetry_repository.get_latest("M001")).timestamp,
            datetime(2026, 1, 1, 0, 30),
        )
        self.assertEqual(
            [item.meter_id for item in await self.telemetry_repository.get_all_latest()],
            ["M001", "M002"],
        )

        older = create_reading(meter_id="M001", timestamp="2025-12-31T23:45:00")
        await self.telemetry_repository.save(older)
        self.assertEqual(
            (await self.telemetry_repository.get_latest("M001")).timestamp,
            datetime(2026, 1, 1, 0, 30),
        )

    async def test_900_and_3600_second_intervals_and_meter_filtering(self):
        fifteen = create_reading(timestamp="2026-01-01T00:00:00")
        hourly = create_reading(meter_id="M006", timestamp="2026-01-01T00:00:00")
        hourly.interval_seconds = 3600
        await self.telemetry_repository.save(fifteen)
        await self.telemetry_repository.save(hourly)

        self.assertEqual(
            (await self.telemetry_repository.get_latest("M001")).interval_seconds,
            900,
        )
        self.assertEqual(
            (await self.telemetry_repository.get_latest("M006")).interval_seconds,
            3600,
        )
        self.assertEqual(await self.telemetry_repository.count(meter_id="M006"), 1)

    async def test_in_memory_and_sqlalchemy_behavioral_parity(self):
        memory = InMemoryTelemetryRepository()
        source = [
            create_reading(meter_id="M002", timestamp="2026-07-01T00:15:00"),
            create_reading(meter_id="M001", timestamp="2026-07-01T00:30:00"),
            create_reading(meter_id="M001", timestamp="2026-07-01T00:00:00"),
        ]
        for reading in source:
            self.assertEqual(await memory.save(reading), True)
            self.assertEqual(await self.telemetry_repository.save(reading), True)

        duplicate = source[0]
        self.assertEqual(await memory.save(duplicate), False)
        self.assertEqual(await self.telemetry_repository.save(duplicate), False)

        self.assertEqual(await memory.count(), await self.telemetry_repository.count())
        self.assertEqual(
            await memory.get_readings(limit=2, offset=1),
            await self.telemetry_repository.get_readings(limit=2, offset=1),
        )
        self.assertEqual(
            await memory.get_all_latest(),
            await self.telemetry_repository.get_all_latest(),
        )
        self.assertEqual(
            await memory.get_readings(
                start=datetime(2026, 7, 1, 0, 15),
                end=datetime(2026, 7, 1, 0, 30),
            ),
            await self.telemetry_repository.get_readings(
                start=datetime(2026, 7, 1, 0, 15),
                end=datetime(2026, 7, 1, 0, 30),
            ),
        )

    async def test_data_survives_database_engine_restart(self):
        reading = create_reading(timestamp="2026-05-01T00:00:00")
        await self.telemetry_repository.save(reading)
        await self.database.dispose()

        self.database = create_database(self.database_url)
        restarted_repository = SQLAlchemyTelemetryRepository(self.database.sessions)
        self.assertEqual(await restarted_repository.get_latest("M001"), reading)

    async def test_websocket_event_follows_commit_and_not_failed_persistence(self):
        manager = ConnectionManager()
        _, queue = manager.connect()
        service = TelemetryService(self.telemetry_repository, self.meter_repository)
        consumer = MQTTConsumer(service, manager)
        reading = create_reading(timestamp="2026-06-01T00:00:00")

        await consumer._process_reading(reading)
        await consumer._process_reading(reading)
        self.assertTrue(
            await self.telemetry_repository.exists("M001", reading.timestamp)
        )
        self.assertEqual(queue.qsize(), 1)
        event = TelemetryUpdatedEvent.model_validate_json(queue.get_nowait())
        self.assertEqual(event.data[0].meter_id, "M001")
        self.assertEqual(event.data[0].interval_seconds, reading.interval_seconds)
        self.assertTrue(queue.empty())

        class FailingRepository:
            async def save(self, _reading):
                raise RuntimeError("database unavailable")

        failed_manager = ConnectionManager()
        _, failed_queue = failed_manager.connect()
        failing_service = TelemetryService(FailingRepository(), self.meter_repository)
        failing_consumer = MQTTConsumer(failing_service, failed_manager)
        with self.assertRaisesRegex(RuntimeError, "database unavailable"):
            await failing_consumer._process_reading(
                create_reading(meter_id="M001", timestamp="2026-06-01T00:15:00")
            )
        self.assertTrue(failed_queue.empty())

    async def test_fastapi_lifespan_installs_and_disposes_persistent_repositories(self):
        class FakeConsumer:
            started = False
            stopped = False

            def __init__(self, **_kwargs):
                pass

            async def start(self):
                self.started = True

            async def stop(self):
                self.stopped = True

        application = FastAPI()
        with patch.object(main_module, "DATABASE_URL", self.database_url), patch.object(
            main_module, "MQTTConsumer", FakeConsumer
        ):
            async with main_module.lifespan(application):
                self.assertEqual(
                    len(await application.state.meter_repository.get_all()), 10
                )
                reading = create_reading(timestamp="2026-08-01T00:00:00")
                service = TelemetryService(
                    application.state.telemetry_repository,
                    application.state.meter_repository,
                )
                self.assertIsNotNone(await service.ingest(reading))
                consumer = application.state.mqtt_consumer
                self.assertTrue(consumer.started)

        self.assertTrue(consumer.stopped)
        self.assertEqual(await self.telemetry_repository.count(), 1)


if __name__ == "__main__":
    unittest.main()
