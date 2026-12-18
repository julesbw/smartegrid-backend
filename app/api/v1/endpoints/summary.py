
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
from app.services.analysis_service import (
    AnalysisSnapshotChangedError,
    AnalysisTooLargeError,
)

from app.schemas.summary import EnergySummary
from app.schemas.analysis import AnalysisErrorResponse


router = APIRouter(
    tags=["Analytics"]
)


@router.get(
    "/summary",
    response_model=EnergySummary,
    summary="Get aggregated energy indicators",
    responses={
        400: {
            "model": AnalysisErrorResponse,
            "description": "Invalid summary range or meter scope",
        },
        404: {
            "model": AnalysisErrorResponse,
            "description": "Unknown meter",
        },
        409: {
            "model": AnalysisErrorResponse,
            "description": "Telemetry changed during a paged repository read",
        },
        413: {
            "model": AnalysisErrorResponse,
            "description": "The selected readings exceed the 10,000 row limit",
        },
    },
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

    except AnalysisTooLargeError as error:

        raise HTTPException(
            status_code=413,
            detail={
                "code": "analysis_reading_limit_exceeded",
                "message": str(error),
                "max_readings": error.limit,
                "requested_readings": error.count,
            },
        ) from error

    except AnalysisSnapshotChangedError as error:

        raise HTTPException(
            status_code=409,
            detail={
                "code": "analysis_snapshot_changed",
                "message": str(error),
            },
        ) from error

    except ValueError as error:

        raise HTTPException(
            status_code=400,
            detail=str(error)
        ) from error
