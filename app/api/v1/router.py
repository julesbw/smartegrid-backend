from fastapi import APIRouter

from app.api.v1.endpoints import (
    analysis,
    meters,
    telemetry,
    summary,
    reports,
)


router = APIRouter()

router.include_router(telemetry.router)
router.include_router(meters.router)
router.include_router(summary.router)
router.include_router(analysis.router)
router.include_router(reports.router)
