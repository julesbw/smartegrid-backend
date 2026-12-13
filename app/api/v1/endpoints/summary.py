
from datetime import datetime

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query
)

from app.api.dependencies import get_summary_service

from app.services.summary_service import (
    EnergySummaryService,
    MeterNotFoundError
)

from app.schemas.summary import EnergySummary


router = APIRouter(
    tags=["Analytics"]
)


@router.get(
    "/summary",
    response_model=EnergySummary,
    summary="Get aggregated energy indicators"
)
async def get_summary(
    start: datetime = Query(...),
    end: datetime = Query(...),
    meter_id: str | None = None,
    service: EnergySummaryService = Depends(
        get_summary_service
    )
):

    try:

        return await service.get_summary(
            meter_id=meter_id,
            start=start,
            end=end
        )

    except MeterNotFoundError as error:

        raise HTTPException(
            status_code=404,
            detail=str(error)
        ) from error

    except ValueError as error:

        raise HTTPException(
            status_code=400,
            detail=str(error)
        ) from error
