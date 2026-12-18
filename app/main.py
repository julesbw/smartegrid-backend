
import logging

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import router as api_router

from app.api.dependencies import (
    get_meter_repository,
    get_telemetry_repository
)

from app.core.config import (
    APP_NAME,
    APP_VERSION,
    API_PREFIX,
    CORS_ORIGINS,
    MQTT_HOST,
    MQTT_PORT
)

from app.mqtt.consumer import MQTTConsumer

from app.services.telemetry_service import TelemetryService

from app.schemas.responses import HealthResponse

from app.websocket.manager import ConnectionManager
from app.websocket.router import router as websocket_router


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)


@asynccontextmanager
async def lifespan(app: FastAPI):

    connection_manager = ConnectionManager()

    app.state.connection_manager = connection_manager

    consumer = None

    try:

        meter_repository = get_meter_repository()

        telemetry_repository = get_telemetry_repository()

        # Preload meter metadata before accepting requests.
        await meter_repository.get_all()

        telemetry_service = TelemetryService(
            telemetry_repository=telemetry_repository,
            meter_repository=meter_repository
        )

        consumer = MQTTConsumer(
            service=telemetry_service,
            connection_manager=connection_manager,
            host=MQTT_HOST,
            port=MQTT_PORT
        )

        app.state.mqtt_consumer = consumer

        await consumer.start()

        yield

    finally:

        try:

            if consumer is not None:

                await consumer.stop()

        finally:

            connection_manager.close_all()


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
    openapi_url="/openapi.json",
    lifespan=lifespan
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

app.include_router(
    websocket_router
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
