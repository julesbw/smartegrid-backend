from dataclasses import asdict
from datetime import datetime
from enum import Enum
from hashlib import sha256
from json import dumps
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.contracts.intervals import IncompleteWindowPolicy
from app.analytics.business.alerts import deterministic_alert_id
from app.services.analysis_service import AnalysisOutcome, MeterAnalysisMetadata


class AnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    meter_ids: list[str] = Field(
        min_length=1,
        max_length=10,
        description="1 to 10 distinct, known meter IDs to analyze.",
    )
    start: datetime = Field(
        description=(
            "Naive ISO 8601 inclusive lower boundary. Up to microsecond "
            "precision is supported; historical timezone is unknown."
        )
    )
    end: datetime = Field(
        description=(
            "Naive ISO 8601 exclusive upper boundary. The query uses "
            "[start, end) and supports microsecond precision."
        )
    )
    aggregation_interval_seconds: int = Field(
        gt=0,
        description="Positive target Business Logic window duration in seconds.",
    )
    incomplete_window_policy: IncompleteWindowPolicy = Field(
        description=(
            "Whether incomplete aligned windows contribute energy results. "
            "Financial and emissions totals remain null for incomplete range coverage."
        )
    )
    analysis_mode: Literal["business_logic"] = Field(
        default="business_logic",
        description="The only implemented analysis mode.",
    )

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

    alert_id: str
    meter_id: str
    alert_source: Literal["business_logic_threshold"]
    alert_type: str
    severity: str
    timestamp: datetime
    message: str
    action: str | None = None


class MeterAnalysisResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    result_id: str
    meter_id: str
    analysis_status: Literal[
        "complete", "incomplete", "insufficient_history", "empty"
    ]
    source_reading_count: int = Field(ge=0)
    analyzed_reading_count: int = Field(ge=0)
    measurement_interval_seconds: int | None = Field(
        default=None,
        gt=0,
        description=(
            "Persisted source interval when all selected readings agree; null "
            "for mixed intervals or no readings."
        ),
    )
    measurement_intervals_seconds: list[int] = Field(
        description="Sorted distinct intervals copied from persisted readings, in seconds."
    )
    source_coverage_seconds: int = Field(
        ge=0,
        description="Sum of selected persisted observation durations, in seconds.",
    )
    source_coverage_ratio: float = Field(
        ge=0,
        le=1,
        description="Source duration divided by requested range duration, capped at 1.0.",
    )
    analyzed_coverage_seconds: int = Field(
        ge=0,
        description="Sum of observation durations included by the window policy, in seconds.",
    )
    window_count: int = Field(ge=0)
    complete_window_count: int = Field(ge=0)
    incomplete_window_count: int = Field(ge=0)
    energy: EnergyAnalysisResponse
    cost: CostAnalysisResponse | None
    cost_status: Literal[
        "available",
        "unavailable_context",
        "insufficient_context",
        "incomplete_coverage",
        "insufficient_history",
        "empty",
    ]
    carbon: CarbonAnalysisResponse | None
    carbon_status: Literal[
        "available",
        "unavailable_context",
        "insufficient_context",
        "incomplete_coverage",
        "insufficient_history",
        "empty",
    ]
    alerts: list[AnalysisAlertResponse]


class AnalysisResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    analysis_id: str = Field(
        description="Stable content identity for an identical analysis result."
    )
    analysis_mode: Literal["business_logic"] = Field(
        description="Mode used to produce this response."
    )
    analysis_status: Literal["complete", "partial", "empty"]
    meter_ids: list[str]
    start: datetime
    end: datetime
    analysis_interval_seconds: int = Field(
        description="Target analysis window duration in seconds."
    )
    aggregation_interval_seconds: int
    incomplete_window_policy: IncompleteWindowPolicy
    source_reading_count: int = Field(ge=0)
    analyzed_reading_count: int = Field(ge=0)
    results: list[MeterAnalysisResponse]

    @classmethod
    def from_outcome(cls, outcome: AnalysisOutcome) -> "AnalysisResponse":
        result_payloads: dict[str, dict[str, Any]] = {}
        for result in outcome.results:
            metadata = outcome.metadata_by_meter[result.meter_id]
            result_payloads[result.meter_id] = {
                "metadata": asdict(metadata),
                "result": asdict(result),
            }

        analysis_id = _stable_id(
            {
                "analysis_mode": outcome.analysis_mode,
                "analysis_status": outcome.analysis_status,
                "meter_ids": sorted(outcome.meter_ids),
                "start": outcome.start,
                "end": outcome.end,
                "analysis_interval_seconds": outcome.aggregation.interval_seconds,
                "incomplete_window_policy": (
                    outcome.aggregation.incomplete_window_policy
                ),
                "meters": result_payloads,
            }
        )

        meter_results = []
        for result in outcome.results:
            metadata: MeterAnalysisMetadata = outcome.metadata_by_meter[
                result.meter_id
            ]
            item = result_payloads[result.meter_id]
            result_id = _stable_id(
                {
                    "analysis_id": analysis_id,
                    "meter_id": result.meter_id,
                    **item,
                }
            )
            output_is_complete = metadata.analysis_status == "complete"
            meter_results.append(
                MeterAnalysisResponse(
                    result_id=result_id,
                    meter_id=result.meter_id,
                    analysis_status=metadata.analysis_status,
                    source_reading_count=metadata.source_reading_count,
                    analyzed_reading_count=metadata.analyzed_reading_count,
                    measurement_interval_seconds=(
                        metadata.measurement_interval_seconds
                    ),
                    measurement_intervals_seconds=list(
                        metadata.measurement_intervals_seconds
                    ),
                    source_coverage_seconds=metadata.source_coverage_seconds,
                    source_coverage_ratio=metadata.source_coverage_ratio,
                    analyzed_coverage_seconds=(
                        metadata.analyzed_coverage_seconds
                    ),
                    window_count=metadata.window_count,
                    complete_window_count=metadata.complete_window_count,
                    incomplete_window_count=metadata.incomplete_window_count,
                    energy=EnergyAnalysisResponse(
                        **result.energy.__dict__
                    ),
                    cost=(
                        CostAnalysisResponse(**result.cost.__dict__)
                        if output_is_complete
                        and metadata.cost_status == "available"
                        and result.cost is not None
                        else None
                    ),
                    cost_status=metadata.cost_status,
                    carbon=(
                        CarbonAnalysisResponse(**result.carbon.__dict__)
                        if output_is_complete
                        and metadata.carbon_status == "available"
                        and result.carbon is not None
                        else None
                    ),
                    carbon_status=metadata.carbon_status,
                    alerts=[
                        AnalysisAlertResponse(
                            alert_id=deterministic_alert_id(
                                result.meter_id,
                                alert.timestamp,
                                alert.alert_type.removeprefix("threshold_"),
                            ),
                            meter_id=result.meter_id,
                            alert_source="business_logic_threshold",
                            **alert.__dict__,
                        )
                        for alert in result.alerts
                    ],
                )
            )

        return cls(
            analysis_id=analysis_id,
            analysis_mode=outcome.analysis_mode,
            analysis_status=outcome.analysis_status,
            meter_ids=list(outcome.meter_ids),
            start=outcome.start,
            end=outcome.end,
            analysis_interval_seconds=outcome.aggregation.interval_seconds,
            aggregation_interval_seconds=outcome.aggregation.interval_seconds,
            incomplete_window_policy=(
                outcome.aggregation.incomplete_window_policy
            ),
            source_reading_count=outcome.source_reading_count,
            analyzed_reading_count=outcome.analyzed_reading_count,
            results=meter_results,
        )


def _stable_id(value: dict[str, Any]) -> str:
    def serialize(value: Any) -> str:
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, Enum):
            return value.value
        raise TypeError(f"Cannot serialize {type(value).__name__}")

    normalized = dumps(value, default=serialize, sort_keys=True, separators=(",", ":"))
    return sha256(normalized.encode("utf-8")).hexdigest()
