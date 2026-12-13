
from functools import lru_cache

from fastapi import Depends

from app.core.config import BUILDING_METADATA_PATH

from app.repositories.meter_repository import (
    MeterRepository,
    CsvMeterRepository,
)

from app.services.meter_service import MeterService

from app.repositories.telemetry_repository import (
    TelemetryRepository,
    InMemoryTelemetryRepository
)

from app.services.telemetry_service import TelemetryService

from app.services.summary_service import EnergySummaryService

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

@lru_cache(maxsize=1)
def get_telemetry_repository() -> TelemetryRepository:

    return InMemoryTelemetryRepository()


def get_telemetry_service(
    telemetry_repository: TelemetryRepository = Depends(
        get_telemetry_repository
    ),
    meter_repository: MeterRepository = Depends(
        get_meter_repository
    )
) -> TelemetryService:

    return TelemetryService(
        telemetry_repository=telemetry_repository,
        meter_repository=meter_repository
    )


def get_summary_service(
    telemetry_repository: TelemetryRepository = Depends(
        get_telemetry_repository
    ),
    meter_repository: MeterRepository = Depends(
        get_meter_repository
    )
) -> EnergySummaryService:

    return EnergySummaryService(
        telemetry_repository=telemetry_repository,
        meter_repository=meter_repository
    )
