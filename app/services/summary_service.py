
from datetime import datetime
from math import fsum

from app.repositories.telemetry_repository import (
    TelemetryRepository
)

from app.repositories.meter_repository import (
    MeterRepository
)

from app.schemas.summary import EnergySummary


class MeterNotFoundError(Exception):
    pass


class EnergySummaryService:

    def __init__(
        self,
        telemetry_repository: TelemetryRepository,
        meter_repository: MeterRepository
    ):

        self.telemetry_repository = telemetry_repository
        self.meter_repository = meter_repository

    async def get_summary(
        self,
        start: datetime,
        end: datetime,
        meter_id: str | None = None
    ) -> EnergySummary:

        # Validate temporal filters.
        for value in (start, end):

            if value.utcoffset() is not None:

                raise ValueError(
                    "Timezone-aware filters "
                    "are not supported yet"
                )

        if start >= end:

            raise ValueError("Invalid time range")

        # Validate the requested meter.
        if meter_id is not None:

            meter = await self.meter_repository.get_by_id(
                meter_id
            )

            if meter is None:

                raise MeterNotFoundError(
                    f"Meter not found: {meter_id}"
                )

        # Retrieve all matching readings.
        readings = (
            await self.telemetry_repository.get_all_readings(
                meter_id=meter_id,
                start=start,
                end=end
            )
        )

        reading_count = len(readings)

        # Energy aggregations.
        total_energy = fsum(
            reading.energy_kwh
            for reading in readings
        )

        total_solar = fsum(
            reading.solar_generation_kwh
            for reading in readings
        )

        total_duration = sum(
            reading.interval_seconds
            for reading in readings
        )

        # Average power weighted by each source measurement duration. The
        # result is a time-weighted average, not an analytical resampling.
        average_power = (
            total_energy * 3_600_000 / total_duration
            if total_duration > 0
            else None
        )

        # Highest observed reading in the selected data, not a claimed
        # instantaneous physical peak.
        peak_power = max(
            (
                reading.power_w
                for reading in readings
            ),
            default=None
        )

        return EnergySummary(
            meter_id=meter_id,
            start=start,
            end=end,
            reading_count=reading_count,
            total_energy_kwh=total_energy,
            average_power_w=average_power,
            peak_power_w=peak_power,
            total_solar_generation_kwh=total_solar,
            total_cost_eur=None,
            total_emissions_kg_co2e=None,
            anomaly_count=None
        )
