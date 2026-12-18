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
        description=(
            "Business Logic analysis mode. Optional AI analysis is selected "
            "independently with ai_analysis_mode."
        ),
    )
    ai_analysis_mode: Literal["retrospective_batch", "live_causal"] | None = Field(
        default=None,
        description=(
            "Optional AI Engine mode. retrospective_batch permits historical "
            "profiles, sustained wastage classification, load shifting and "
            "recommendations. live_causal returns chronological anomaly and "
            "spike results only. AI requires a 3600-second analysis interval; "
            "omitting or null skips AI analysis."
        ),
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
        if (
            self.ai_analysis_mode is not None
            and self.aggregation_interval_seconds != 3600
        ):
            raise ValueError(
                "AI analysis requires aggregation_interval_seconds=3600"
            )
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


class AIAnalysisSummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_readings: int = Field(
        ge=0, description="Complete hourly observations evaluated by the AI Engine."
    )
    total_energy_kwh: float = Field(
        ge=0, description="Energy across evaluated hourly observations, in kWh."
    )
    total_anomalies: int = Field(ge=0, description="Hourly anomaly findings.")
    total_spikes: int = Field(ge=0, description="Hourly spike findings.")
    abnormal_spikes: int = Field(ge=0)
    normal_peaks: int = Field(ge=0)
    wastage_events: int = Field(ge=0)
    wastage_hours: int = Field(ge=0)
    potential_wasted_kwh: float = Field(ge=0)
    wastage_percentage: float = Field(ge=0)
    total_alerts: int = Field(ge=0)
    total_recommendations: int = Field(ge=0)


class AIHourlyProfileResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile_id: str
    meter_id: str
    hour: int = Field(ge=0, le=23)
    average_kwh: float = Field(ge=0, description="Average hourly energy, in kWh.")
    median_kwh: float = Field(ge=0, description="Median hourly energy, in kWh.")
    observations: int = Field(ge=0)
    classification: Literal["PEAK", "LOW", "NORMAL"]


class AIDailyTrendResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trend_id: str
    meter_id: str
    date: str
    energy_kwh: float = Field(ge=0, description="Daily energy, in kWh.")


class AIFindingResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finding_id: str
    meter_id: str
    finding_type: Literal["anomaly", "spike", "wastage"] = Field(
        description="AI Engine finding type; threshold alerts are separate."
    )
    timestamp: datetime
    energy_kwh: float = Field(ge=0, description="Observed hourly energy, in kWh.")


class AIConsumptionTrendResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trend_id: str
    meter_id: str
    timestamp: datetime
    energy_kwh: float = Field(ge=0, description="Observed hourly energy, in kWh.")
    occupied: bool
    baseline_kwh: float | None = Field(default=None, ge=0)
    anomaly: bool
    spike: bool
    abnormal_spike: bool
    wastage: bool
    findings: list[AIFindingResponse]


class AIRecommendationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recommendation_id: str
    meter_id: str
    category: str
    priority: str
    message: str
    potential_savings_kwh: float | None = Field(
        default=None, ge=0, description="Potential energy savings, in kWh."
    )
    peak_reduction_percentage: float | None = Field(
        default=None, ge=0, description="Potential peak reduction, as a percent."
    )


class AIAlertResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alert_id: str
    meter_id: str
    alert_source: Literal["ai_engine"] = Field(
        default="ai_engine",
        description="Marks this as an AI Engine alert, separate from threshold alerts.",
    )
    ai_analysis_mode: Literal["retrospective_batch", "live_causal"]
    alert_type: str
    severity: str
    timestamp: datetime
    message: str
    action: str | None = None


class AILoadShiftingResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    meter_id: str
    from_hour: int = Field(ge=0, le=23)
    to_hour: int = Field(ge=0, le=23)
    shifted_kwh: float = Field(ge=0)
    original_peak: float = Field(ge=0)
    new_peak: float = Field(ge=0)
    peak_reduction: float = Field(ge=0)
    reduction_percentage: float = Field(ge=0)
    recommendation: str


class AIAnalysisResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    result_id: str = Field(description="Stable content identity for this AI result.")
    meter_id: str
    ai_analysis_mode: Literal["retrospective_batch", "live_causal"] = Field(
        description="Mode used for this meter's AI Engine analysis."
    )
    source_interval_seconds: int = Field(
        gt=0, description="Persisted source measurement interval, in seconds."
    )
    analysis_interval_seconds: int = Field(
        gt=0, description="AI analysis window duration, currently 3600 seconds."
    )
    source_reading_count: int = Field(
        ge=0, description="Raw persisted readings selected for this meter."
    )
    complete_window_count: int = Field(
        ge=0, description="Complete hourly observations evaluated by the AI Engine."
    )
    incomplete_window_count: int = Field(
        ge=0, description="Incomplete aligned hourly windows excluded from AI input."
    )
    insufficient_history: bool = Field(
        description=(
            "True when there is no complete hourly input or no same-hour, "
            "same-occupancy baseline could be established."
        )
    )
    summary: AIAnalysisSummaryResponse
    hourly_profile: list[AIHourlyProfileResponse]
    daily_trends: list[AIDailyTrendResponse]
    consumption_trends: list[AIConsumptionTrendResponse]
    load_shifting: AILoadShiftingResponse | None
    recommendations: list[AIRecommendationResponse]
    alerts: list[AIAlertResponse]

    @classmethod
    def from_execution(cls, execution) -> "AIAnalysisResponse":
        result_id = execution.result_id
        result = execution.result
        return cls(
            result_id=result_id,
            meter_id=execution.meter_id,
            ai_analysis_mode=execution.mode.value,
            source_interval_seconds=execution.source_interval_seconds,
            analysis_interval_seconds=execution.analysis_interval_seconds,
            source_reading_count=execution.source_reading_count,
            complete_window_count=execution.complete_window_count,
            incomplete_window_count=execution.incomplete_window_count,
            insufficient_history=execution.insufficient_history,
            summary=AIAnalysisSummaryResponse(**asdict(result.summary)),
            hourly_profile=[
                AIHourlyProfileResponse(
                    profile_id=_stable_id(
                        {"result_id": result_id, "hour": item.hour}
                    ),
                    meter_id=execution.meter_id,
                    **asdict(item),
                )
                for item in result.hourly_profile
            ],
            daily_trends=[
                AIDailyTrendResponse(
                    trend_id=_stable_id(
                        {"result_id": result_id, "date": item.date}
                    ),
                    meter_id=execution.meter_id,
                    **asdict(item),
                )
                for item in result.daily_trends
            ],
            consumption_trends=[
                _ai_consumption_trend_response(execution, item)
                for item in result.consumption_trends
            ],
            load_shifting=(
                AILoadShiftingResponse(
                    scenario_id=_stable_id(
                        {"result_id": result_id, "scenario": asdict(result.load_shifting)}
                    ),
                    meter_id=execution.meter_id,
                    **asdict(result.load_shifting),
                )
                if result.load_shifting is not None
                else None
            ),
            recommendations=[
                AIRecommendationResponse(
                    recommendation_id=_stable_id(
                        {
                            "result_id": result_id,
                            "index": index,
                            "recommendation": asdict(item),
                        }
                    ),
                    meter_id=execution.meter_id,
                    **asdict(item),
                )
                for index, item in enumerate(result.recommendations)
            ],
            alerts=[
                AIAlertResponse(
                    alert_id=_stable_id(
                        {
                            "engine_alert_id": execution.alert_ids[index],
                            "result_id": result_id,
                            "ai_analysis_mode": execution.mode.value,
                        }
                    ),
                    meter_id=execution.meter_id,
                    ai_analysis_mode=execution.mode.value,
                    **asdict(item),
                )
                for index, item in enumerate(result.alerts)
            ],
        )


def _ai_consumption_trend_response(
    execution,
    item,
) -> AIConsumptionTrendResponse:
    result_id = execution.result_id
    finding_types = []
    if item.anomaly:
        finding_types.append("anomaly")
    if item.spike:
        finding_types.append("spike")
    if item.wastage:
        finding_types.append("wastage")
    findings = [
        AIFindingResponse(
            finding_id=_stable_id(
                {
                    "result_id": result_id,
                    "meter_id": execution.meter_id,
                    "timestamp": item.timestamp,
                    "finding_type": finding_type,
                }
            ),
            meter_id=execution.meter_id,
            finding_type=finding_type,
            timestamp=item.timestamp,
            energy_kwh=item.energy_kwh,
        )
        for finding_type in finding_types
    ]
    return AIConsumptionTrendResponse(
        trend_id=_stable_id(
            {
                "result_id": result_id,
                "meter_id": execution.meter_id,
                "timestamp": item.timestamp,
            }
        ),
        meter_id=execution.meter_id,
        timestamp=item.timestamp,
        energy_kwh=item.energy_kwh,
        occupied=item.occupied,
        baseline_kwh=item.baseline,
        anomaly=item.anomaly,
        spike=item.spike,
        abnormal_spike=item.abnormal_spike,
        wastage=item.wastage,
        findings=findings,
    )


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
    ai_status: Literal[
        "not_requested",
        "complete",
        "incomplete_coverage",
        "insufficient_history",
        "empty",
        "unavailable_context",
    ]
    ai_status_reason: str | None = Field(
        description="Stable context error code when ai_status is unavailable_context."
    )
    ai_analysis: AIAnalysisResponse | None = Field(
        description="Typed per-meter AI result, null when not requested or unavailable."
    )
    alerts: list[AnalysisAlertResponse] = Field(
        description="Business Logic threshold alerts only; AI alerts are nested under ai_analysis."
    )


class AnalysisResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    analysis_id: str = Field(
        description="Stable content identity for an identical analysis result."
    )
    analysis_mode: Literal["business_logic"] = Field(
        description="Mode used to produce this response."
    )
    ai_analysis_mode: Literal["retrospective_batch", "live_causal"] | None = Field(
        description="Selected AI Engine mode, or null when AI analysis was not requested."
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
                "ai_status": outcome.ai_status_by_meter[result.meter_id],
                "ai_status_reason": outcome.ai_context_error_by_meter[
                    result.meter_id
                ],
                "ai_execution": (
                    asdict(outcome.ai_results_by_meter[result.meter_id])
                    if result.meter_id in outcome.ai_results_by_meter
                    else None
                ),
            }

        analysis_id = _stable_id(
            {
                "analysis_mode": outcome.analysis_mode,
                "ai_analysis_mode": outcome.ai_analysis_mode,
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
                    ai_status=outcome.ai_status_by_meter[result.meter_id],
                    ai_status_reason=outcome.ai_context_error_by_meter[
                        result.meter_id
                    ],
                    ai_analysis=(
                        AIAnalysisResponse.from_execution(
                            outcome.ai_results_by_meter[result.meter_id]
                        )
                        if result.meter_id in outcome.ai_results_by_meter
                        else None
                    ),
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
            ai_analysis_mode=outcome.ai_analysis_mode,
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
