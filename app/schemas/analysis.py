from datetime import datetime
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.contracts.intervals import IncompleteWindowPolicy
from app.services.analysis_service import AnalysisOutcome


class AnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    meter_ids: list[str] = Field(min_length=1, max_length=10)
    start: datetime
    end: datetime
    aggregation_interval_seconds: int = Field(gt=0)
    incomplete_window_policy: IncompleteWindowPolicy

    @field_validator("meter_ids")
    @classmethod
    def unique_meter_ids(cls, values: list[str]) -> list[str]:
        if any(not value.strip() for value in values):
            raise ValueError("Meter IDs must be non-empty strings")
        if len(set(values)) != len(values):
            raise ValueError("Duplicate meter IDs are not allowed")
        return values

    @model_validator(mode="after")
    def validate_time_range(self) -> Self:
        for field_name in ("start", "end"):
            value = getattr(self, field_name)
            if value.utcoffset() is not None:
                raise ValueError(
                    "Timezone-aware timestamps are not supported for analysis"
                )
        if self.start >= self.end:
            raise ValueError("Analysis start must be before end")
        return self


class AnalysisLimitErrorDetail(BaseModel):
    code: str
    message: str
    max_readings: int
    requested_readings: int


class AnalysisSnapshotErrorDetail(BaseModel):
    code: str
    message: str


class AnalysisErrorResponse(BaseModel):
    """HTTP error envelope returned by the analysis endpoint."""

    detail: (
        str
        | AnalysisLimitErrorDetail
        | AnalysisSnapshotErrorDetail
        | list[dict[str, Any]]
    )


class EnergyAnalysisResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_energy_kwh: float
    solar_generation_kwh: float
    grid_import_kwh: float
    grid_export_kwh: float
    battery_charge_kwh: float
    battery_discharge_kwh: float
    net_grid_energy_kwh: float


class CostAnalysisResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    peak_energy_kwh: float
    off_peak_energy_kwh: float
    weekend_energy_kwh: float
    peak_cost_eur: float
    off_peak_cost_eur: float
    weekend_cost_eur: float
    total_cost_eur: float
    theoretical_cost_eur: float
    energy_savings_eur: float
    savings_percentage: float
    export_revenue_eur: float
    net_cost_eur: float


class CarbonAnalysisResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    grid_import_kwh: float
    emission_factor_kg_co2e_per_kwh: float | None
    carbon_emissions_kg_co2e: float
    carbon_emissions_tonnes_co2e: float
    method: str


class AnalysisAlertResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alert_type: str
    severity: str
    timestamp: datetime
    message: str
    action: str | None = None


class MeterAnalysisResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    meter_id: str
    source_reading_count: int = Field(ge=0)
    analyzed_reading_count: int = Field(ge=0)
    energy: EnergyAnalysisResponse
    cost: CostAnalysisResponse | None
    carbon: CarbonAnalysisResponse | None
    alerts: list[AnalysisAlertResponse]


class AnalysisResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    meter_ids: list[str]
    start: datetime
    end: datetime
    aggregation_interval_seconds: int
    incomplete_window_policy: IncompleteWindowPolicy
    source_reading_count: int = Field(ge=0)
    analyzed_reading_count: int = Field(ge=0)
    results: list[MeterAnalysisResponse]

    @classmethod
    def from_outcome(cls, outcome: AnalysisOutcome) -> "AnalysisResponse":
        meter_results = []
        for result in outcome.results:
            source_count = outcome.source_readings_by_meter[result.meter_id]
            analyzed_count = outcome.analyzed_readings_by_meter[result.meter_id]
            complete_window_coverage = source_count == analyzed_count
            meter_results.append(
                MeterAnalysisResponse(
                    meter_id=result.meter_id,
                    source_reading_count=source_count,
                    analyzed_reading_count=analyzed_count,
                    energy=EnergyAnalysisResponse(
                        **result.energy.__dict__
                    ),
                    cost=(
                        CostAnalysisResponse(**result.cost.__dict__)
                        if complete_window_coverage and result.cost is not None
                        else None
                    ),
                    carbon=(
                        CarbonAnalysisResponse(**result.carbon.__dict__)
                        if complete_window_coverage and result.carbon is not None
                        else None
                    ),
                    alerts=[
                        AnalysisAlertResponse(**alert.__dict__)
                        for alert in result.alerts
                    ],
                )
            )

        return cls(
            meter_ids=list(outcome.meter_ids),
            start=outcome.start,
            end=outcome.end,
            aggregation_interval_seconds=outcome.aggregation.interval_seconds,
            incomplete_window_policy=(
                outcome.aggregation.incomplete_window_policy
            ),
            source_reading_count=outcome.source_reading_count,
            analyzed_reading_count=outcome.analyzed_reading_count,
            results=meter_results,
        )
