
import unittest

from app.core.config import BUILDING_METADATA_PATH

from app.repositories.meter_repository import (
    CsvMeterRepository
)

from app.repositories.telemetry_repository import (
    InMemoryTelemetryRepository
)

from app.services.telemetry_service import TelemetryService

from tests.test_telemetry_repository import create_reading


class TestTelemetryService(
    unittest.IsolatedAsyncioTestCase
):

    async def asyncSetUp(self):

        self.meter_repository = CsvMeterRepository(
            BUILDING_METADATA_PATH
        )

        self.telemetry_repository = (
            InMemoryTelemetryRepository()
        )

        self.service = TelemetryService(
            telemetry_repository=self.telemetry_repository,
            meter_repository=self.meter_repository
        )

    async def test_ingest(self):

        result = await self.service.ingest(
            create_reading()
        )

        self.assertIsNotNone(result)
        self.assertEqual(result.meter_id, "M001")
        self.assertEqual(result.building_type, "Home")
        self.assertIsNone(result.anomaly)

        self.assertEqual(
            await self.telemetry_repository.count(),
            1
        )

    async def test_ingest_preserves_complete_validated_record(self):

        reading = create_reading(
            timestamp="2026-01-01T01:00:00"
        )

        reading.interval_seconds = 3600
        reading.occupancy = 4
        reading.temperature_c = 12.5
        reading.battery_charge_kwh = 0.4
        reading.battery_discharge_kwh = 0.2
        reading.battery_soc_kwh = 3.7
        reading.grid_import_kwh = 0.6
        reading.grid_export_kwh = 0.1

        processed = await self.service.ingest(reading)
        stored = await self.telemetry_repository.get_latest("M001")

        self.assertEqual(stored, reading)
        self.assertEqual(stored.interval_seconds, 3600)
        self.assertEqual(stored.occupancy, 4)
        self.assertEqual(stored.temperature_c, 12.5)
        self.assertEqual(stored.battery_charge_kwh, 0.4)
        self.assertEqual(stored.battery_discharge_kwh, 0.2)
        self.assertEqual(stored.battery_soc_kwh, 3.7)
        self.assertEqual(stored.grid_import_kwh, 0.6)
        self.assertEqual(stored.grid_export_kwh, 0.1)
        self.assertEqual(stored.published_at, reading.published_at)
        self.assertEqual(processed.interval_seconds, 3600)

        self.assertNotIn("occupancy", processed.model_dump())
        self.assertIsNone(processed.estimated_cost_eur)
        self.assertIsNone(processed.grid_emissions_kg_co2e)
        self.assertIsNone(processed.anomaly)

    async def test_duplicate(self):

        reading = create_reading()

        await self.service.ingest(reading)

        result = await self.service.ingest(reading)

        self.assertIsNone(result)

    async def test_unknown_meter(self):

        reading = create_reading(
            meter_id="M999"
        )

        with self.assertRaises(ValueError):

            await self.service.ingest(reading)

        self.assertEqual(
            await self.telemetry_repository.count(),
            0
        )

    async def test_building_mismatch(self):

        reading = create_reading()

        reading.building_id = "B999"

        with self.assertRaises(ValueError):

            await self.service.ingest(reading)

    async def test_latest(self):

        await self.service.ingest(
            create_reading()
        )

        result = await self.service.get_latest(
            "M001"
        )

        self.assertIsNotNone(result)
        self.assertEqual(result.building_type, "Home")

    async def test_multiple_meters(self):

        await self.service.ingest(
            create_reading(meter_id="M001")
        )

        await self.service.ingest(
            create_reading(meter_id="M006")
        )

        result = await self.service.get_all_latest()

        self.assertEqual(result.count, 2)

        self.assertEqual(
            result.data[0].building_type,
            "Home"
        )

        self.assertEqual(
            result.data[1].building_type,
            "Office"
        )

    async def test_historical_readings(self):

        for minute in [0, 15, 30, 45]:

            await self.service.ingest(
                create_reading(
                    timestamp=(
                        f"2026-01-01T00:{minute:02d}:00"
                    )
                )
            )

        response = await self.service.get_readings(
            meter_id="M001",
            limit=2,
            offset=1
        )

        self.assertEqual(response.count, 2)

        self.assertEqual(
            response.data[0].timestamp.minute,
            15
        )

    async def test_empty_repository(self):

        response = await self.service.get_all_latest()

        self.assertEqual(response.count, 0)
        self.assertEqual(response.data, [])

    async def test_invalid_pagination(self):

        with self.assertRaises(ValueError):

            await self.service.get_readings(limit=0)

        with self.assertRaises(ValueError):

            await self.service.get_readings(limit=1001)


if __name__ == "__main__":

    unittest.main()
