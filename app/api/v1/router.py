from fastapi import APIRouter

from app.api.v1.endpoints import meters, telemetry


router = APIRouter()

router.include_router(telemetry.router)
router.include_router(meters.router)