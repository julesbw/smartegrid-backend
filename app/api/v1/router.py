from fastapi import APIRouter

from app.api.v1.endpoints import (
    meters,
    telemetry,
    summary
)


router = APIRouter()

router.include_router(telemetry.router)
router.include_router(meters.router)
router.include_router(summary.router)