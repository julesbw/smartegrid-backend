
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import router as api_router

from app.core.config import (
    APP_NAME,
    APP_VERSION,
    API_PREFIX,
    CORS_ORIGINS,
)

from app.schemas.responses import HealthResponse


app = FastAPI(
    title=APP_NAME,
    version=APP_VERSION,
    description=(
        "Central backend for SmartEGrid. "
        "Provides smart meter telemetry, energy analytics, "
        "historical data, and real-time communication."
    ),
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json"
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"]
)


app.include_router(
    api_router,
    prefix=API_PREFIX
)


@app.get(
    "/health",
    response_model=HealthResponse,
    tags=["System"]
)
async def health_check():

    return HealthResponse(
        status="ok",
        version=APP_VERSION
    )
