"""Internal analytical result structures.

These structures are intentionally separate from ``TelemetryReading``.  They
describe derived windows and alerts without introducing another raw telemetry
model or changing the Phase 1 public contracts.
"""

from dataclasses import dataclass
from datetime import datetime

from app.contracts.analytics import AnalysisAlert


@dataclass(frozen=True)
class AggregatedWindow:
    """Derived values for one meter and one analytical window.

    ``timestamp`` values are naive by design because the current backend has
    not established a historical source timezone.  ``source_keys`` identifies
    the complete source observations used for this window.
    """

    meter_id: str
    start: datetime
    end: datetime
    source_keys: tuple[tuple[str, datetime], ...]
    source_reading_count: int
    coverage_seconds: int
    complete: bool
    total_energy_kwh: float
    solar_generation_kwh: float
    grid_import_kwh: float
    grid_export_kwh: float
    battery_charge_kwh: float
    battery_discharge_kwh: float
    average_power_w: float | None
    observed_peak_power_w: float | None

    @property
    def net_grid_energy_kwh(self) -> float:
        return self.grid_import_kwh - self.grid_export_kwh


@dataclass(frozen=True)
class ThresholdAlert:
    """A deterministic threshold alert before public contract projection."""

    alert_id: str
    meter_id: str
    timestamp: datetime
    metric: str
    measured_value: float
    threshold: float
    exceedance_percentage: float
    severity: str
    notification_sent: bool = False

    @property
    def message(self) -> str:
        return (
            f"{self.metric} exceeded the configured threshold: "
            f"{self.measured_value:.4f} > {self.threshold:.4f}"
        )

    def to_contract(self) -> AnalysisAlert:
        """Project into the unchanged Phase 1 alert contract.

        The internal deterministic ID is retained by this structure.  The
        current Phase 1 ``AnalysisAlert`` does not expose it; that is a future
        contract-extension candidate.
        """

        return AnalysisAlert(
            alert_type=f"threshold_{self.metric}",
            severity=self.severity,
            timestamp=self.timestamp,
            message=self.message,
        )


@dataclass(frozen=True)
class PeriodVariance:
    previous_value: float
    current_value: float
    absolute_variance: float
    percentage_variance: float | None
    trend: str
