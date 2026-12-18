
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.processed_reading import ProcessedReading


class TelemetryUpdatedEvent(BaseModel):

    model_config = ConfigDict(
        extra="forbid"
    )

    type: Literal["telemetry.updated"] = "telemetry.updated"

    version: Literal["1.0"] = "1.0"

    data: list[ProcessedReading] = Field(min_length=1)
