
import unittest

from datetime import datetime, timezone

from app.core.config import BUILDING_METADATA_PATH

from app.repositories.meter_repository import (
    CsvMeterRepository
)

from app.repositories.telemetry_repository import (
    InMemoryTelemetryRepository
)

from app.services.summary_service import (
    EnergySummaryService,
    MeterNotFoundError
)

from tests.test_telemetry_repository import create_reading


class TestEnergySummaryService(
    unittest.IsolatedAsyncioTestCase
):

    async def asyncSetUp(self):

        self.meter_repository = CsvMeterRepository(
            BUILDING_METADATA_PATH
        )

        self.repository = InMemoryTelemetryRepository()

        self.service = EnergySummaryService(
            telemetry_repository=self.repository,
            meter_repository=self.meter_repository
        )

        self.start = datetime(2026, 1, 1, 0, 0)
        self.end = datetime(2026, 1, 2, 0, 0)

    async def test_empty_summary(self):

        result = await self.service.get_summary(
            start=self.start,
            end=self.end,
            meter_id="M001"
        )

        self.assertEqual(result.reading_count, 0)
        self.assertEqual(result.total_energy_kwh, 0)
        self.assertIsNone(result.average_power_w)
        self.assertIsNone(result.peak_power_w)

    async def test_total_energy(self):

        await self.repository.save(
            create_reading(
                power_w=400
            )
        )

        await self.repository.save(
            create_reading(
                timestamp="2026-01-01T00:15:00",
                power_w=800
            )
        )

        result = await self.service.get_summary(
            start=self.start,
            end=self.end,
            meter_id="M001"
        )

        self.assertEqual(result.reading_count, 2)

        self.assertAlmostEqual(
            result.total_energy_kwh,
            0.3
        )

    async def test_average_power(self):

        await self.repository.save(
            create_reading(power_w=400)
        )

        await self.repository.save(
            create_reading(
                timestamp="2026-01-01T00:15:00",
                power_w=800
            )
        )

        result = await self.service.get_summary(
            start=self.start,
            end=self.end
        )

        self.assertAlmostEqual(
            result.average_power_w,
            600
        )

    async def test_weighted_average(self):

        first = create_reading(
            power_w=300
        )

        second = create_reading(
            timestamp="2026-01-01T00:15:00",
            power_w=600
        )

        second.interval_seconds = 3600
        second.energy_kwh = 0.6
        second.grid_import_kwh = 0.6

        await self.repository.save(first)
        await self.repository.save(second)

        result = await self.service.get_summary(
            start=self.start,
            end=self.end
        )

        self.assertAlmostEqual(
            result.average_power_w,
            540
        )

    async def test_peak_power(self):

        await self.repository.save(
            create_reading(power_w=400)
        )

        await self.repository.save(
            create_reading(
                timestamp="2026-01-01T00:15:00",
                power_w=900
            )
        )

        result = await self.service.get_summary(
            start=self.start,
            end=self.end
        )

        self.assertEqual(
            result.peak_power_w,
            900
        )

    async def test_multiple_meters(self):

        await self.repository.save(
            create_reading(
                meter_id="M001",
                power_w=400
            )
        )

        await self.repository.save(
            create_reading(
                meter_id="M002",
                power_w=800
            )
        )

        result = await self.service.get_summary(
            start=self.start,
            end=self.end
        )

        self.assertEqual(result.reading_count, 2)

        self.assertAlmostEqual(
            result.total_energy_kwh,
            0.3
        )

    async def test_meter_filter(self):

        await self.repository.save(
            create_reading(meter_id="M001")
        )

        await self.repository.save(
            create_reading(meter_id="M002")
        )

        result = await self.service.get_summary(
            start=self.start,
            end=self.end,
            meter_id="M001"
        )

        self.assertEqual(result.reading_count, 1)

    async def test_time_filter(self):

        for minute in [0, 15, 30, 45]:

            await self.repository.save(
                create_reading(
                    timestamp=(
                        f"2026-01-01T00:{minute:02d}:00"
                    )
                )
            )

        result = await self.service.get_summary(
            start=datetime(2026, 1, 1, 0, 15),
            end=datetime(2026, 1, 1, 0, 45)
        )

        self.assertEqual(result.reading_count, 2)

    async def test_solar_generation(self):

        reading = create_reading()

        reading.solar_generation_kwh = 0.05

        await self.repository.save(reading)

        result = await self.service.get_summary(
            start=self.start,
            end=self.end
        )

        self.assertAlmostEqual(
            result.total_solar_generation_kwh,
            0.05
        )

    async def test_invalid_time_range(self):

        with self.assertRaises(ValueError):

            await self.service.get_summary(
                start=self.end,
                end=self.start
            )

    async def test_timezone_aware_filter(self):

        with self.assertRaises(ValueError):

            await self.service.get_summary(
                start=self.start.replace(
                    tzinfo=timezone.utc
                ),
                end=self.end
            )

    async def test_unknown_meter(self):

        with self.assertRaises(MeterNotFoundError):

            await self.service.get_summary(
                start=self.start,
                end=self.end,
                meter_id="M999"
            )

    async def test_missing_analytics(self):

        await self.repository.save(
            create_reading()
        )

        result = await self.service.get_summary(
            start=self.start,
            end=self.end
        )

        self.assertIsNone(result.total_cost_eur)
        self.assertIsNone(result.total_emissions_kg_co2e)
        self.assertIsNone(result.anomaly_count)

    async def test_summary_is_not_paginated(self):

        from datetime import timedelta

        for i in range(120):

            timestamp = (
                self.start + timedelta(minutes=5 * i)
            )

            reading = create_reading(
                timestamp=timestamp.isoformat(),
                power_w=600
            )

            reading.interval_seconds = 300
            reading.energy_kwh = 0.05
            reading.grid_import_kwh = 0.05

            await self.repository.save(reading)

        result = await self.service.get_summary(
            start=self.start,
            end=self.end
        )

        self.assertEqual(result.reading_count, 120)

        self.assertAlmostEqual(
            result.total_energy_kwh,
            6.0
        )


if __name__ == "__main__":

    unittest.main()
