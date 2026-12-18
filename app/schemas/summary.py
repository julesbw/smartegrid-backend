from datetime import datetime

from pydantic import BaseModel, Field


class EnergySummary(BaseModel):

    meter_id: str | None = None

    start: datetime
    end: datetime

    reading_count: int = Field(ge=0)

    total_energy_kwh: float = Field(ge=0)

    average_power_w: float | None = Field(
        default=None,
        ge=0
    )

    peak_power_w: float | None = Field(
        default=None,
        ge=0
    )

    total_solar_generation_kwh: float = Field(ge=0)

    total_cost_eur: float | None = Field(
        default=None,
        ge=0
    )

    total_emissions_kg_co2e: float | None = Field(
        default=None,
        ge=0
    )

    anomaly_count: int | None = Field(
        default=None,
        ge=0
    )