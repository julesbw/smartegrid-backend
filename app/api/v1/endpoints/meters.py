
from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import get_meter_service

from app.services.meter_service import MeterService

from app.schemas.meter import Meter
from app.schemas.responses import MeterListResponse


router = APIRouter(
    prefix="/meters",
    tags=["Meters"]
)


@router.get(
    "",
    response_model=MeterListResponse,
    summary="List all smart meters"
)
async def get_meters(
    service: MeterService = Depends(
        get_meter_service
    )
):

    return await service.get_meters()


@router.get(
    "/{meter_id}",
    response_model=Meter,
    summary="Get smart meter by ID"
)
async def get_meter(
    meter_id: str,
    service: MeterService = Depends(
        get_meter_service
    )
):

    meter = await service.get_meter(meter_id)

    if meter is None:

        raise HTTPException(
            status_code=404,
            detail="Meter not found"
        )

    return meter
