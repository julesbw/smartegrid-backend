
"""Frontend-facing projection of a validated telemetry record."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ProcessedReading(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False
    )

    # Identification
    meter_id: str = Field(min_length=1)
    building_type: str = Field(min_length=1)

    # Measurement time
    timestamp: datetime
    interval_seconds: int = Field(gt=0)

    # Energy measurements
    power_w: float = Field(ge=0)
    energy_kwh: float = Field(ge=0)
    solar_generation_kwh: float = Field(ge=0)

    # Business logic
    tariff_band: str | None = None

    estimated_cost_eur: float | None = Field(
        default=None,
        ge=0
    )

    grid_emissions_kg_co2e: float | None = Field(
        default=None,
        ge=0
    )

    # Anomaly detection
    anomaly: int | None = Field(
        default=None,
        ge=0,
        le=1
    )

    anomaly_type: str | None = None
