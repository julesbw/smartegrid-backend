from fastapi import APIRouter

from app.api.v1.endpoints import meters


router = APIRouter()

router.include_router(meters.router)