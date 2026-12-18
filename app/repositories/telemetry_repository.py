                  
import asyncio

from datetime import datetime
from typing import Protocol

from app.schemas.telemetry import TelemetryReading


class TelemetryRepository(Protocol):
    """Async contract for idempotent raw telemetry persistence and queries."""

    async def save(
        self,
        reading: TelemetryReading
    ) -> bool:
        ...

    async def exists(
        self,
        meter_id: str,
        timestamp: datetime
    ) -> bool:
        """Return whether the meter/timestamp key is already stored.

        ``save`` remains the authoritative atomic duplicate prevention
        operation. Callers must not use this method as a check-then-save flow.
        """
        ...

    async def get_latest(
        self,
        meter_id: str
    ) -> TelemetryReading | None:
        ...

    async def get_all_latest(
        self
    ) -> list[TelemetryReading]:
        ...

    async def get_readings(
        self,
        meter_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 100,
        offset: int = 0
    ) -> list[TelemetryReading]:
        ...

    async def count(
        self,
        meter_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None
    ) -> int:
        ...

    async def get_all_readings(
        self,
        meter_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None
    ) -> list[TelemetryReading]:
        ...


class InMemoryTelemetryRepository:

    def __init__(self):

        self._readings: dict[
            tuple[str, datetime],
            TelemetryReading
        ] = {}

        self._latest: dict[
            str,
            TelemetryReading
        ] = {}

        self._lock = asyncio.Lock()

    async def save(
        self,
        reading: TelemetryReading
    ) -> bool:

        key = (
            reading.meter_id,
            reading.timestamp
        )

        async with self._lock:

            if key in self._readings:
                return False

            self._readings[key] = reading

            latest = self._latest.get(
                reading.meter_id
            )

            if (
                latest is None
                or reading.timestamp > latest.timestamp
            ):

                self._latest[reading.meter_id] = reading

            return True

    async def exists(
        self,
        meter_id: str,
        timestamp: datetime
    ) -> bool:

        async with self._lock:

            return (meter_id, timestamp) in self._readings

    async def get_latest(
        self,
        meter_id: str
    ) -> TelemetryReading | None:

        async with self._lock:

            return self._latest.get(meter_id)

    async def get_all_latest(
        self
    ) -> list[TelemetryReading]:

        async with self._lock:

            return sorted(
                self._latest.values(),
                key=lambda reading: reading.meter_id
            )

    def _filter_readings(
        self,
        meter_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None
    ) -> list[TelemetryReading]:

        return [
            reading
            for reading in self._readings.values()
            if (
                meter_id is None
                or reading.meter_id == meter_id
            )
            and (
                start is None
                or reading.timestamp >= start
            )
            and (
                end is None
                or reading.timestamp < end
            )
        ]

    async def get_readings(
        self,
        meter_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 100,
        offset: int = 0
    ) -> list[TelemetryReading]:

        if limit <= 0 or offset < 0:
            raise ValueError("Invalid pagination")

        if start is not None and end is not None:
            if start >= end:
                raise ValueError("Invalid time range")

        async with self._lock:

            readings = self._filter_readings(
                meter_id=meter_id,
                start=start,
                end=end
            )

            readings.sort(
                key=lambda reading: (
                    reading.timestamp,
                    reading.meter_id
                )
            )

            return readings[offset:offset + limit]

    async def count(
        self,
        meter_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None
    ) -> int:

        async with self._lock:

            return len(
                self._filter_readings(
                    meter_id=meter_id,
                    start=start,
                    end=end
                )
            )

    async def clear(self) -> None:

        async with self._lock:

            self._readings.clear()
            self._latest.clear()

    
    async def get_all_readings(
        self,
        meter_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None
    ) -> list[TelemetryReading]:

        if start is not None and end is not None:
            if start >= end:
                raise ValueError("Invalid time range")

        async with self._lock:

            readings = self._filter_readings(
                meter_id=meter_id,
                start=start,
                end=end
            )

            readings.sort(
                key=lambda reading: (
                    reading.timestamp,
                    reading.meter_id
                )
            )

            return readings

