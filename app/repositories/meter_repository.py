
import asyncio

from pathlib import Path
from typing import Protocol

import pandas as pd

from app.schemas.meter import Meter


class MeterRepository(Protocol):
    """Async contract for read-only meter metadata access."""

    async def get_all(self) -> list[Meter]:
        ...

    async def get_by_id(
        self,
        meter_id: str
    ) -> Meter | None:
        ...


class CsvMeterRepository:

    def __init__(self, file_path: Path):

        self.file_path = file_path
        self._meters: dict[str, Meter] | None = None

        self._lock = asyncio.Lock()

    def _load_meters(self) -> dict[str, Meter]:

        df = pd.read_csv(
            self.file_path,
            dtype={
                "meter_id": str,
                "building_id": str,
                "building_type": str,
            }
        )

        meters = {}

        for row in df.to_dict(orient="records"):

            meter = Meter(
                meter_id=row["meter_id"],
                building_id=row["building_id"],
                building_type=row["building_type"],
            )

            if meter.meter_id in meters:

                raise ValueError(
                    f"Duplicate meter: {meter.meter_id}"
                )

            meters[meter.meter_id] = meter

        return meters

    async def _ensure_loaded(self) -> None:

        if self._meters is not None:
            return

        async with self._lock:

            if self._meters is None:

                self._meters = await asyncio.to_thread(
                    self._load_meters
                )

    async def get_all(self) -> list[Meter]:

        await self._ensure_loaded()

        assert self._meters is not None

        return sorted(
            self._meters.values(),
            key=lambda meter: meter.meter_id
        )

    async def get_by_id(
        self,
        meter_id: str
    ) -> Meter | None:

        await self._ensure_loaded()

        assert self._meters is not None

        return self._meters.get(meter_id)
