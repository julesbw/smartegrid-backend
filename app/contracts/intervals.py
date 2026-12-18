"""Interval value objects used by ingestion, simulation, and analysis.

These values deliberately describe different clocks:

* a telemetry reading's measurement interval describes the source observation;
* the simulator publishing cadence describes when MQTT messages are emitted;
* an :class:`AggregationSpec` describes an analytical output window.
"""

from dataclasses import dataclass
from enum import Enum


MEASUREMENT_INTERVAL_15_MINUTES_SECONDS = 900
MEASUREMENT_INTERVAL_60_MINUTES_SECONDS = 3600
DEFAULT_SIMULATOR_PUBLISH_INTERVAL_SECONDS = 5.0


class IncompleteWindowPolicy(str, Enum):
    """Policy for an aggregation window with incomplete source data."""

    EXCLUDE = "exclude"
    INCLUDE_PARTIAL = "include_partial"


@dataclass(frozen=True)
class AggregationSpec:
    """Requested analytical aggregation semantics.

    ``interval_seconds`` is the target output window. It does not alter the
    ``interval_seconds`` stored on any source :class:`TelemetryReading`.
    """

    interval_seconds: int
    incomplete_window_policy: IncompleteWindowPolicy = (
        IncompleteWindowPolicy.EXCLUDE
    )

    def __post_init__(self) -> None:
        if self.interval_seconds <= 0:
            raise ValueError("Aggregation interval must be positive")
