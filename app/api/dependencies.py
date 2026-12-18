
from fastapi import Depends, Request

from app.repositories.meter_repository import MeterRepository

from app.services.meter_service import MeterService

from app.repositories.telemetry_repository import (
    TelemetryRepository,
)

from app.services.telemetry_service import TelemetryService

from app.services.summary_service import EnergySummaryService
from app.services.analysis_service import AnalysisService

def get_meter_repository(request: Request) -> MeterRepository:
    return request.app.state.meter_repository


def get_meter_service(
    repository: MeterRepository = Depends(get_meter_repository),
) -> MeterService:
    return MeterService(repository)

def get_telemetry_repository(request: Request) -> TelemetryRepository:
    return request.app.state.telemetry_repository


def get_analysis_service(request: Request) -> AnalysisService:
    return request.app.state.analysis_service

def get_telemetry_service(
    telemetry_repository: TelemetryRepository = Depends(get_telemetry_repository),
    meter_repository: MeterRepository = Depends(get_meter_repository),
) -> TelemetryService:

    return TelemetryService(
        telemetry_repository=telemetry_repository,
        meter_repository=meter_repository
    )


def get_summary_service(
    telemetry_repository: TelemetryRepository = Depends(get_telemetry_repository),
    meter_repository: MeterRepository = Depends(get_meter_repository),
    analysis_service: AnalysisService = Depends(get_analysis_service),
) -> EnergySummaryService:

    return EnergySummaryService(
        telemetry_repository=telemetry_repository,
        meter_repository=meter_repository,
        analysis_service=analysis_service,
    )
