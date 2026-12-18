"""Minimal typed ports for future Business Logic and AI Engine adapters.

The ports accept the backend's existing validated ``TelemetryReading`` model.
They do not expose pandas or any feature-branch implementation detail to the
MQTT consumer or the public API.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.contracts.intervals import AggregationSpec
from app.schemas.telemetry import TelemetryReading


@dataclass(frozen=True)
class AnalyticsRequest:
    """Validated readings and the scope in which an adapter must analyze them."""

    readings: tuple[TelemetryReading, ...]
    meter_ids: tuple[str, ...]
    start: datetime
    end: datetime
    aggregation: AggregationSpec
    flexible_load_kwh: float = 1.0

    def __post_init__(self) -> None:
        if not self.meter_ids:
            raise ValueError("At least one meter is required")

        if self.start >= self.end:
            raise ValueError("Analysis start must be before end")

        if self.flexible_load_kwh <= 0:
            raise ValueError("Flexible load must be positive")

        requested_meters = set(self.meter_ids)
        reading_meters = {
            reading.meter_id
            for reading in self.readings
        }

        if not reading_meters.issubset(requested_meters):
            raise ValueError(
                "Readings contain meters outside the analysis scope"
            )


@dataclass(frozen=True)
class EnergyAnalysis:
    """Energy totals returned by the Business Logic energy services."""

    total_energy_kwh: float
    solar_generation_kwh: float
    grid_import_kwh: float
    grid_export_kwh: float
    battery_charge_kwh: float
    battery_discharge_kwh: float
    net_grid_energy_kwh: float


@dataclass(frozen=True)
class CostAnalysis:
    """Cost summary matching the current Business Logic cost service."""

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


@dataclass(frozen=True)
class CarbonAnalysis:
    """Carbon summary matching static, dynamic, and reference calculations."""

    grid_import_kwh: float
    emission_factor_kg_co2e_per_kwh: float | None
    carbon_emissions_kg_co2e: float
    carbon_emissions_tonnes_co2e: float
    method: str


@dataclass(frozen=True)
class AnalysisAlert:
    """Common alert fields shared by the Business Logic and AI outputs."""

    alert_type: str
    severity: str
    timestamp: datetime
    message: str
    action: str | None = None


@dataclass(frozen=True)
class Recommendation:
    """Common recommendation fields emitted by the AI Engine."""

    category: str
    priority: str
    message: str
    potential_savings_kwh: float | None = None
    peak_reduction_percentage: float | None = None


@dataclass(frozen=True)
class BusinessLogicResult:
    """Per-meter Business Logic result.

    Cost and carbon are optional because the current validated MQTT model does
    not carry tariff rates or emission factors.
    """

    meter_id: str
    energy: EnergyAnalysis
    cost: CostAnalysis | None
    carbon: CarbonAnalysis | None
    alerts: tuple[AnalysisAlert, ...]


@dataclass(frozen=True)
class AIAnalysisSummary:
    """Summary fields returned by ``ai_engine.engine.analyze_energy``."""

    total_readings: int
    total_energy_kwh: float
    total_anomalies: int
    total_spikes: int
    abnormal_spikes: int
    normal_peaks: int
    wastage_events: int
    wastage_hours: int
    potential_wasted_kwh: float
    wastage_percentage: float
    total_alerts: int
    total_recommendations: int


@dataclass(frozen=True)
class AIHourlyProfile:
    hour: int
    average_kwh: float
    median_kwh: float
    observations: int
    classification: str


@dataclass(frozen=True)
class AIDailyTrend:
    date: str
    energy_kwh: float


@dataclass(frozen=True)
class AIConsumptionTrend:
    timestamp: datetime
    energy_kwh: float
    occupied: bool
    baseline: float | None
    anomaly: bool
    spike: bool
    abnormal_spike: bool
    wastage: bool


@dataclass(frozen=True)
class AILoadShifting:
    from_hour: int
    to_hour: int
    shifted_kwh: float
    original_peak: float
    new_peak: float
    peak_reduction: float
    reduction_percentage: float
    recommendation: str


@dataclass(frozen=True)
class AIAnalysisResult:
    """Typed representation of the current AI Engine response envelope."""

    meter_id: str
    summary: AIAnalysisSummary
    hourly_profile: tuple[AIHourlyProfile, ...]
    daily_trends: tuple[AIDailyTrend, ...]
    consumption_trends: tuple[AIConsumptionTrend, ...]
    load_shifting: AILoadShifting | None
    recommendations: tuple[Recommendation, ...]
    alerts: tuple[AnalysisAlert, ...]


class BusinessLogicPort(Protocol):
    """Async adapter boundary for the existing Business Logic services."""

    async def analyze(
        self,
        request: AnalyticsRequest
    ) -> tuple[BusinessLogicResult, ...]:
        ...


class AIEnginePort(Protocol):
    """Async adapter boundary for the current single-meter AI engine."""

    async def analyze(
        self,
        request: AnalyticsRequest
    ) -> tuple[AIAnalysisResult, ...]:
        ...
