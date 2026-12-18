
from datetime import datetime

from app.repositories.meter_repository import MeterRepository

from app.repositories.telemetry_repository import (
    TelemetryRepository
)

from app.schemas.telemetry import TelemetryReading

from app.schemas.processed_reading import ProcessedReading

from app.schemas.responses import (
    LatestReadingsResponse,
    ReadingsResponse
)


class TelemetryService:
    """Validate meter ownership, persist raw telemetry, and project readings."""

    def __init__(
        self,
        telemetry_repository: TelemetryRepository,
        meter_repository: MeterRepository
    ):

        self.telemetry_repository = telemetry_repository
        self.meter_repository = meter_repository

    async def ingest(
        self,
        reading: TelemetryReading
    ) -> ProcessedReading | None:
        """Persist a validated raw record using atomic repository semantics."""

        meter = await self.meter_repository.get_by_id(
            reading.meter_id
        )

        if meter is None:
            raise ValueError(
                f"Unknown meter: {reading.meter_id}"
            )

        if meter.building_id != reading.building_id:
            raise ValueError(
                f"Building mismatch for meter "
                f"{reading.meter_id}"
            )

        saved = await self.telemetry_repository.save(
            reading
        )

        if not saved:
            return None

        return self._to_processed(
            reading,
            meter.building_type
        )

    @staticmethod
    def _to_processed(
        reading: TelemetryReading,
        building_type: str
    ) -> ProcessedReading:
        """Build the frontend projection without fabricating analytics."""

        return ProcessedReading(
            meter_id=reading.meter_id,
            building_type=building_type,
            timestamp=reading.timestamp,
            interval_seconds=reading.interval_seconds,
            power_w=reading.power_w,
            energy_kwh=reading.energy_kwh,
            solar_generation_kwh=(
                reading.solar_generation_kwh
            ),
            tariff_band=None,
            estimated_cost_eur=None,
            grid_emissions_kg_co2e=None,
            anomaly=None,
            anomaly_type=None
        )

    async def _enrich(
        self,
        reading: TelemetryReading
    ) -> ProcessedReading:

        meter = await self.meter_repository.get_by_id(
            reading.meter_id
        )

        if meter is None:
            raise ValueError(
                f"Unknown meter: {reading.meter_id}"
            )

        return self._to_processed(
            reading,
            meter.building_type
        )

    async def get_latest(
        self,
        meter_id: str
    ) -> ProcessedReading | None:

        reading = await self.telemetry_repository.get_latest(
            meter_id
        )

        if reading is None:
            return None

        return await self._enrich(reading)

    async def get_all_latest(
        self
    ) -> LatestReadingsResponse:

        readings = (
            await self.telemetry_repository.get_all_latest()
        )

        processed = [
            await self._enrich(reading)
            for reading in readings
        ]

        return LatestReadingsResponse(
            count=len(processed),
            data=processed
        )

    async def get_readings(
        self,
        meter_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 100,
        offset: int = 0
    ) -> ReadingsResponse:

        if not 1 <= limit <= 1000:
            raise ValueError("Invalid limit")

        if offset < 0:
            raise ValueError("Invalid offset")

        for value in (start, end):
            if value is not None and value.utcoffset() is not None:
                raise ValueError(
                    "Timezone-aware filters are not supported yet"
                )

        if start is not None and end is not None:
            if start >= end:
                raise ValueError("Invalid time range")

        readings = await self.telemetry_repository.get_readings(
            meter_id=meter_id,
            start=start,
            end=end,
            limit=limit,
            offset=offset
        )

        processed = [
            await self._enrich(reading)
            for reading in readings
        ]

        return ReadingsResponse(
            meter_id=meter_id,
            start=start,
            end=end,
            count=len(processed),
            limit=limit,
            offset=offset,
            data=processed
        )
