
from functools import lru_cache

from fastapi import Depends

from app.core.config import BUILDING_METADATA_PATH

from app.repositories.meter_repository import (
    MeterRepository,
    CsvMeterRepository,
)

from app.services.meter_service import MeterService


@lru_cache(maxsize=1)
def get_meter_repository() -> MeterRepository:

    return CsvMeterRepository(
        BUILDING_METADATA_PATH
    )


def get_meter_service(
    repository: MeterRepository = Depends(
        get_meter_repository
    )
) -> MeterService:

    return MeterService(repository)
