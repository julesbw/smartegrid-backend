from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.meter import Meter
from app.schemas.processed_reading import ProcessedReading


class HealthResponse(BaseModel):

    status: str
    version: str


class MeterListResponse(BaseModel):

    count: int = Field(ge=0)
    data: list[Meter]


class LatestReadingsResponse(BaseModel):

    count: int = Field(ge=0)
    data: list[ProcessedReading]


class ReadingsResponse(BaseModel):

    meter_id: str | None = None

    start: datetime | None = None
    end: datetime | None = None

    count: int = Field(ge=0)

    limit: int = Field(gt=0)
    offset: int = Field(ge=0)

    data: list[ProcessedReading]