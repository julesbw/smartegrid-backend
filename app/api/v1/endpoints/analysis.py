from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import get_analysis_service
from app.contracts.intervals import AggregationSpec
from app.schemas.analysis import (
    AnalysisErrorResponse,
    AnalysisRequest,
    AnalysisResponse,
)
from app.services.analysis_service import (
    AnalysisRequestError,
    AnalysisService,
    AnalysisSnapshotChangedError,
    AnalysisTooLargeError,
    NoAnalysisReadingsError,
    UnknownAnalysisMeterError,
)


router = APIRouter(tags=["Analysis"])


@router.post(
    "/analysis",
    response_model=AnalysisResponse,
    summary="Analyze a bounded selection of persistent telemetry",
    responses={
        404: {
            "model": AnalysisErrorResponse,
            "description": "Unknown meter or no readings in the selected range",
        },
        409: {
            "model": AnalysisErrorResponse,
            "description": "Telemetry changed during a paged repository read",
        },
        413: {
            "model": AnalysisErrorResponse,
            "description": "The selected readings exceed the 10,000 row limit",
        },
        422: {
            "model": AnalysisErrorResponse,
            "description": "Invalid request or unsupported analytical interval",
        },
    },
)
async def analyze_readings(
    request: AnalysisRequest,
    service: AnalysisService = Depends(get_analysis_service),
) -> AnalysisResponse:
    try:
        outcome = await service.analyze(
            meter_ids=request.meter_ids,
            start=request.start,
            end=request.end,
            aggregation=AggregationSpec(
                interval_seconds=request.aggregation_interval_seconds,
                incomplete_window_policy=request.incomplete_window_policy,
            ),
        )
    except UnknownAnalysisMeterError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except NoAnalysisReadingsError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except AnalysisTooLargeError as error:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail={
                "code": "analysis_reading_limit_exceeded",
                "message": str(error),
                "max_readings": error.limit,
                "requested_readings": error.count,
            },
        ) from error
    except AnalysisSnapshotChangedError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "analysis_snapshot_changed",
                "message": str(error),
            },
        ) from error
    except (AnalysisRequestError, ValueError, OverflowError) as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error

    return AnalysisResponse.from_outcome(outcome)
