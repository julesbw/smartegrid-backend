
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, ConfigDict


class TelemetryReading(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False
    )

    schema_version: Literal["1.0"]

    meter_id: str = Field(min_length=1)
    building_id: str = Field(min_length=1)

    timestamp: datetime
    published_at: datetime

    interval_seconds: int = Field(gt=0)

    voltage_v: float = Field(ge=0)
    current_a: float = Field(ge=0)

    power_factor: float = Field(
        ge=0,
        le=1
    )

    power_w: float = Field(ge=0)
    energy_kwh: float = Field(ge=0)

    occupancy: int = Field(ge=0)
    temperature_c: float

    solar_generation_kwh: float = Field(ge=0)

    battery_charge_kwh: float = Field(ge=0)
    battery_discharge_kwh: float = Field(ge=0)
    battery_soc_kwh: float = Field(ge=0)

    grid_import_kwh: float = Field(ge=0)
    grid_export_kwh: float = Field(ge=0)
