"""Map backend telemetry into the AI Engine's explicit hourly input."""

from __future__ import annotations

from collections import defaultdict
from math import fsum

import pandas as pd

from app.analytics.business.aggregation import aggregate_readings
from app.analytics.business.types import AggregatedWindow
from app.analytics.business.validation import validate_readings, validate_request_range
from app.analytics.ai.types import AIInputBatch
from app.contracts.analytics import AnalyticsRequest
from app.contracts.intervals import AggregationSpec, IncompleteWindowPolicy
from app.schemas.telemetry import TelemetryReading


AI_ANALYSIS_INTERVAL_SECONDS = 3600
SUPPORTED_SOURCE_INTERVALS = {900, 3600}


class AIAnalysisContextError(ValueError):
    """The selected meter lacks context required by the AI adapter."""

    def __init__(self, meter_id: str, code: str, message: str):
        self.meter_id = meter_id
        self.code = code
        super().__init__(message)


def _temperature(readings: list[TelemetryReading]) -> float | None:
    values = [
        (reading.temperature_c, reading.interval_seconds)
        for reading in readings
        if reading.temperature_c is not None
        and not pd.isna(reading.temperature_c)
    ]
    if not values:
        return None
    duration = sum(seconds for _, seconds in values)
    return fsum(value * seconds for value, seconds in values) / duration


def _occupancy(readings: list[TelemetryReading]) -> bool | None:
    values = [reading.occupancy for reading in readings]
    if not values or any(value is None or pd.isna(value) for value in values):
        return None

    # Conservative policy: one occupied source interval makes the hourly
    # analysis input occupied, avoiding false wastage during partial occupancy.
    return any(int(value) > 0 for value in values)


def _window_row(
    window: AggregatedWindow,
    source_by_key: dict[tuple[str, object], TelemetryReading],
) -> dict:
    source = [source_by_key[key] for key in window.source_keys]
    occupied = _occupancy(source)
    if occupied is None:
        raise AIAnalysisContextError(
            window.meter_id,
            "missing_occupancy",
            f"Missing occupancy context for {window.meter_id} {window.start}",
        )

    return {
        "meter_id": window.meter_id,
        "timestamp": window.start,
        "energy_kwh": window.total_energy_kwh,
        "occupied": occupied,
        "temperature": _temperature(source),
        "source_interval_seconds": source[0].interval_seconds,
    }


def map_request_to_hourly_batches(
    request: AnalyticsRequest,
) -> tuple[AIInputBatch, ...]:
    """Create one complete-hour input context per meter.

    The request's analysis interval must be explicit and hourly. Source
    intervals may be 900 or 3600 seconds. Missing source hours are omitted,
    never compressed into adjacent synthetic observations.
    """

    validate_request_range(request.start, request.end)
    if request.aggregation.interval_seconds != AI_ANALYSIS_INTERVAL_SECONDS:
        raise ValueError(
            "The AI Engine requires an explicit 3600-second analysis interval"
        )

    validate_readings(
        request.readings,
        meter_ids=request.meter_ids,
        start=request.start,
        end=request.end,
    )

    by_meter: dict[str, list[TelemetryReading]] = defaultdict(list)
    for reading in request.readings:
        by_meter[reading.meter_id].append(reading)

    source_intervals = {
        meter_id: {reading.interval_seconds for reading in readings}
        for meter_id, readings in by_meter.items()
    }
    for meter_id, intervals in source_intervals.items():
        if not intervals.issubset(SUPPORTED_SOURCE_INTERVALS):
            raise AIAnalysisContextError(
                meter_id,
                "unsupported_measurement_interval",
                f"Unsupported AI source interval for {meter_id}: {sorted(intervals)}",
            )
        if len(intervals) > 1:
            raise AIAnalysisContextError(
                meter_id,
                "mixed_measurement_intervals",
                f"Mixed 900/3600-second observations are not supported for {meter_id}",
            )

    all_windows = aggregate_readings(
        request.readings,
        AggregationSpec(
            AI_ANALYSIS_INTERVAL_SECONDS,
            IncompleteWindowPolicy.INCLUDE_PARTIAL,
        ),
        request.start,
        request.end,
    )
    complete_windows = [window for window in all_windows if window.complete]
    incomplete_windows = [window for window in all_windows if not window.complete]

    source_by_key = {
        (reading.meter_id, reading.timestamp): reading
        for reading in request.readings
    }
    windows_by_meter: dict[str, list[AggregatedWindow]] = defaultdict(list)
    for window in complete_windows:
        windows_by_meter[window.meter_id].append(window)

    incomplete_by_meter: dict[str, int] = defaultdict(int)
    for window in incomplete_windows:
        incomplete_by_meter[window.meter_id] += 1

    empty_columns = [
        "meter_id",
        "timestamp",
        "energy_kwh",
        "occupied",
        "temperature",
        "source_interval_seconds",
    ]
    batches: list[AIInputBatch] = []
    for meter_id in sorted(request.meter_ids):
        readings = by_meter.get(meter_id, [])
        intervals = source_intervals.get(meter_id, set())
        source_interval = next(iter(intervals), AI_ANALYSIS_INTERVAL_SECONDS)
        rows = [
            _window_row(window, source_by_key)
            for window in sorted(
                windows_by_meter.get(meter_id, []),
                key=lambda item: item.start,
            )
        ]
        frame = pd.DataFrame(rows, columns=empty_columns)
        batches.append(
            AIInputBatch(
                meter_id=meter_id,
                frame=frame,
                start=request.start,
                end=request.end,
                source_interval_seconds=source_interval,
                analysis_interval_seconds=AI_ANALYSIS_INTERVAL_SECONDS,
                source_reading_count=len(readings),
                complete_window_count=len(rows),
                incomplete_window_count=incomplete_by_meter.get(meter_id, 0),
                insufficient_history=len(rows) < 3,
            )
        )

    return tuple(batches)
