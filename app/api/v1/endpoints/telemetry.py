
from datetime import datetime

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query
)

from app.api.dependencies import get_telemetry_service

from app.services.telemetry_service import TelemetryService

from app.schemas.responses import (
    LatestReadingsResponse,
    ReadingsResponse
)


router = APIRouter(
    tags=["Telemetry"]
)


@router.get(
    "/meters/latest",
    response_model=LatestReadingsResponse,
    summary="Get latest readings from all meters"
)
async def get_latest_readings(
    service: TelemetryService = Depends(
        get_telemetry_service
    )
):

    return await service.get_all_latest()


@router.get(
    "/readings",
    response_model=ReadingsResponse,
    summary="Get historical meter readings"
)
async def get_readings(
    meter_id: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    service: TelemetryService = Depends(
        get_telemetry_service
    )
):

    try:

        return await service.get_readings(
            meter_id=meter_id,
            start=start,
            end=end,
            limit=limit,
            offset=offset
        )

    except ValueError as error:

        raise HTTPException(
            status_code=400,
            detail=str(error)
        ) from error
