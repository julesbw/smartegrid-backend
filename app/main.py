
import logging

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import router as api_router

from app.core.config import (
    APP_NAME,
    APP_VERSION,
    API_PREFIX,
    CORS_ORIGINS,
    MQTT_HOST,
    MQTT_PORT,
    DATABASE_URL,
    BUILDING_METADATA_PATH,
)

from app.analytics.business.adapter import BusinessLogicAdapter
from app.db.engine import create_database, require_migrated_schema
from app.db.metadata import initialize_meter_metadata
from app.repositories.sqlalchemy_meter_repository import SQLAlchemyMeterRepository
from app.repositories.sqlalchemy_telemetry_repository import (
    SQLAlchemyTelemetryRepository,
)

from app.mqtt.consumer import MQTTConsumer

from app.services.telemetry_service import TelemetryService
from app.services.analysis_service import AnalysisService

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
    database = None

    try:

        database = create_database(DATABASE_URL)
        app.state.database = database

        await require_migrated_schema(database)
        await initialize_meter_metadata(
            database.sessions,
            BUILDING_METADATA_PATH,
        )

        meter_repository = SQLAlchemyMeterRepository(database.sessions)
        telemetry_repository = SQLAlchemyTelemetryRepository(database.sessions)
        app.state.meter_repository = meter_repository
        app.state.telemetry_repository = telemetry_repository

        # No tariff, export compensation, or meter-to-region policy is
        # established yet. Explicit None providers keep financial and carbon
        # calculations unavailable until a caller supplies verified context.
        business_logic_adapter = BusinessLogicAdapter(
            tariff_provider=None,
            carbon_provider=None,
            thresholds={},
        )
        analysis_service = AnalysisService(
            telemetry_repository=telemetry_repository,
            meter_repository=meter_repository,
            adapter=business_logic_adapter,
        )
        app.state.analysis_service = analysis_service

        # Fail startup if metadata could not be loaded from the persistent store.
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
            if database is not None:
                await database.dispose()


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
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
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
