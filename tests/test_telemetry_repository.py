
import unittest

from datetime import datetime, timezone

from app.repositories.telemetry_repository import (
    InMemoryTelemetryRepository
)

from app.schemas.telemetry import TelemetryReading


def create_reading(
    meter_id="M001",
    timestamp="2026-01-01T00:00:00",
    power_w=314.47
):

    return TelemetryReading(
        schema_version="1.0",
        meter_id=meter_id,
        building_id=f"B{meter_id[1:]}",
        timestamp=timestamp,
        published_at=datetime.now(timezone.utc),
        interval_seconds=900,
        voltage_v=230.0,
        current_a=power_w / 230.0,
        power_factor=1.0,
        power_w=power_w,
        energy_kwh=power_w / 4000,
        occupancy=0,
        temperature_c=20.0,
        solar_generation_kwh=0.0,
        battery_charge_kwh=0.0,
        battery_discharge_kwh=0.0,
        battery_soc_kwh=0.0,
        grid_import_kwh=power_w / 4000,
        grid_export_kwh=0.0
    )


class TestTelemetryRepository(
    unittest.IsolatedAsyncioTestCase
):

    async def asyncSetUp(self):

        self.repository = (
            InMemoryTelemetryRepository()
        )

    async def test_save(self):

        reading = create_reading()

        result = await self.repository.save(reading)

        self.assertTrue(result)

        self.assertEqual(
            await self.repository.count(),
            1
        )

    async def test_duplicate(self):

        reading = create_reading()

        await self.repository.save(reading)

        result = await self.repository.save(reading)

        self.assertFalse(result)

        self.assertEqual(
            await self.repository.count(),
            1
        )

    async def test_exists_is_advisory_and_matches_composite_key(self):

        reading = create_reading()

        self.assertFalse(
            await self.repository.exists(
                reading.meter_id,
                reading.timestamp
            )
        )

        await self.repository.save(reading)

        self.assertTrue(
            await self.repository.exists(
                reading.meter_id,
                reading.timestamp
            )
        )

        self.assertFalse(
            await self.repository.exists(
                reading.meter_id,
                datetime(2026, 1, 1, 0, 15)
            )
        )

    async def test_latest(self):

        first = create_reading(
            timestamp="2026-01-01T00:00:00"
        )

        second = create_reading(
            timestamp="2026-01-01T00:15:00"
        )

        await self.repository.save(first)
        await self.repository.save(second)

        latest = await self.repository.get_latest(
            "M001"
        )

        self.assertEqual(latest, second)

    async def test_out_of_order(self):

        first = create_reading(
            timestamp="2026-01-01T00:00:00"
        )

        second = create_reading(
            timestamp="2026-01-01T00:15:00"
        )

        await self.repository.save(second)
        await self.repository.save(first)

        latest = await self.repository.get_latest(
            "M001"
        )

        self.assertEqual(latest, second)

    async def test_multiple_meters(self):

        await self.repository.save(
            create_reading(meter_id="M001")
        )

        await self.repository.save(
            create_reading(meter_id="M002")
        )

        readings = (
            await self.repository.get_all_latest()
        )

        self.assertEqual(len(readings), 2)

    async def test_filter_by_meter(self):

        await self.repository.save(
            create_reading(meter_id="M001")
        )

        await self.repository.save(
            create_reading(meter_id="M002")
        )

        readings = await self.repository.get_readings(
            meter_id="M001"
        )

        self.assertEqual(len(readings), 1)

        self.assertEqual(
            readings[0].meter_id,
            "M001"
        )

    async def test_time_filter(self):

        for minute in [0, 15, 30, 45]:

            await self.repository.save(
                create_reading(
                    timestamp=(
                        f"2026-01-01T00:{minute:02d}:00"
                    )
                )
            )

        readings = await self.repository.get_readings(
            start=datetime(2026, 1, 1, 0, 15),
            end=datetime(2026, 1, 1, 0, 45)
        )

        self.assertEqual(len(readings), 2)

    async def test_pagination(self):

        for minute in [0, 15, 30, 45]:

            await self.repository.save(
                create_reading(
                    timestamp=(
                        f"2026-01-01T00:{minute:02d}:00"
                    )
                )
            )

        readings = await self.repository.get_readings(
            limit=2,
            offset=1
        )

        self.assertEqual(len(readings), 2)

        self.assertEqual(
            readings[0].timestamp.minute,
            15
        )

    async def test_unknown_meter(self):

        latest = await self.repository.get_latest(
            "M999"
        )

        self.assertIsNone(latest)

    async def test_clear(self):

        await self.repository.save(
            create_reading()
        )

        await self.repository.clear()

        self.assertEqual(
            await self.repository.count(),
            0
        )

        self.assertEqual(
            await self.repository.get_all_latest(),
            []
        )


if __name__ == "__main__":

    unittest.main()
