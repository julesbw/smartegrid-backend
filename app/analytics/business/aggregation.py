"""Interval-aware aggregation over validated telemetry observations."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from math import fsum, floor
from typing import Iterable

from app.analytics.business.types import AggregatedWindow
from app.analytics.business.validation import validate_readings, validate_request_range
from app.contracts.intervals import AggregationSpec, IncompleteWindowPolicy
from app.schemas.telemetry import TelemetryReading


class AggregationError(ValueError):
    """Base error for ambiguous or unsupported source observations."""


class OverlappingObservationError(AggregationError):
    pass


class PartialObservationError(AggregationError):
    pass


_NAIVE_EPOCH = datetime(1970, 1, 1)


def _window_start(timestamp: datetime, interval_seconds: int) -> datetime:
    """Align naive timestamps to a deterministic civil-time epoch."""

    elapsed = (timestamp - _NAIVE_EPOCH).total_seconds()
    return _NAIVE_EPOCH + timedelta(
        seconds=floor(elapsed / interval_seconds) * interval_seconds
    )


def _window_end(timestamp: datetime, interval_seconds: int) -> datetime:
    return timestamp + timedelta(seconds=interval_seconds)


def _validate_non_overlapping(
    readings: Iterable[TelemetryReading],
) -> None:
    by_meter: dict[str, list[TelemetryReading]] = defaultdict(list)
    for reading in readings:
        by_meter[reading.meter_id].append(reading)

    for meter_id, meter_readings in by_meter.items():
        ordered = sorted(meter_readings, key=lambda item: item.timestamp)
        previous_end: datetime | None = None
        previous_timestamp: datetime | None = None

        for reading in ordered:
            observation_end = reading.timestamp + timedelta(
                seconds=reading.interval_seconds
            )
            if previous_timestamp == reading.timestamp:
                raise AggregationError(
                    f"Duplicate observation for {meter_id} at {reading.timestamp}"
                )
            if previous_end is not None and reading.timestamp < previous_end:
                raise OverlappingObservationError(
                    f"Overlapping observations for {meter_id} near {reading.timestamp}"
                )
            previous_timestamp = reading.timestamp
            previous_end = observation_end


def aggregate_readings(
    readings: Iterable[TelemetryReading],
    aggregation: AggregationSpec,
    start: datetime,
    end: datetime,
) -> tuple[AggregatedWindow, ...]:
    """Aggregate complete source observations into independent meter windows.

    Source timestamps are interpreted as interval starts.  A source observation
    must fit wholly inside one target window; observations crossing a boundary
    are rejected instead of being prorated or distributed.
    """

    validate_request_range(start, end)
    if aggregation.interval_seconds <= 0:
        raise ValueError("Aggregation interval must be positive")

    materialized = validate_readings(
        readings,
        start=start,
        end=end,
    )
    _validate_non_overlapping(materialized)

    by_meter: dict[str, list[TelemetryReading]] = defaultdict(list)
    for reading in materialized:
        observation_end = reading.timestamp + timedelta(
            seconds=reading.interval_seconds
        )
        if observation_end > end:
            raise PartialObservationError(
                "A source observation crosses the requested range end; "
                "explicit allocation is required"
            )

        window_start = _window_start(
            reading.timestamp,
            aggregation.interval_seconds,
        )
        window_end = _window_end(
            window_start,
            aggregation.interval_seconds,
        )
        if observation_end > window_end:
            raise PartialObservationError(
                f"Observation at {reading.timestamp} crosses the "
                f"{aggregation.interval_seconds}-second window boundary"
            )
        by_meter[reading.meter_id].append(reading)

    windows: list[AggregatedWindow] = []
    for meter_id in sorted(by_meter):
        grouped: dict[datetime, list[TelemetryReading]] = defaultdict(list)
        for reading in by_meter[meter_id]:
            grouped[
                _window_start(reading.timestamp, aggregation.interval_seconds)
            ].append(reading)

        for window_start in sorted(grouped):
            window_end = _window_end(
                window_start,
                aggregation.interval_seconds,
            )
            source = sorted(grouped[window_start], key=lambda item: item.timestamp)
            coverage_seconds = sum(item.interval_seconds for item in source)
            covered_start = source[0].timestamp
            covered_end = max(
                item.timestamp + timedelta(seconds=item.interval_seconds)
                for item in source
            )

            contiguous = all(
                current.timestamp
                == previous.timestamp + timedelta(
                    seconds=previous.interval_seconds
                )
                for previous, current in zip(source, source[1:])
            )
            complete = (
                covered_start == window_start
                and covered_end == window_end
                and coverage_seconds == aggregation.interval_seconds
                and contiguous
            )

            if (
                not complete
                and aggregation.incomplete_window_policy
                == IncompleteWindowPolicy.EXCLUDE
            ):
                continue

            total_energy = fsum(item.energy_kwh for item in source)
            total_duration = coverage_seconds
            average_power = (
                total_energy * 3_600_000 / total_duration
                if total_duration > 0
                else None
            )

            windows.append(
                AggregatedWindow(
                    meter_id=meter_id,
                    start=window_start,
                    end=window_end,
                    source_keys=tuple(
                        (item.meter_id, item.timestamp) for item in source
                    ),
                    source_reading_count=len(source),
                    coverage_seconds=coverage_seconds,
                    complete=complete,
                    total_energy_kwh=total_energy,
                    solar_generation_kwh=fsum(
                        item.solar_generation_kwh for item in source
                    ),
                    grid_import_kwh=fsum(
                        item.grid_import_kwh for item in source
                    ),
                    grid_export_kwh=fsum(
                        item.grid_export_kwh for item in source
                    ),
                    battery_charge_kwh=fsum(
                        item.battery_charge_kwh for item in source
                    ),
                    battery_discharge_kwh=fsum(
                        item.battery_discharge_kwh for item in source
                    ),
                    average_power_w=average_power,
                    observed_peak_power_w=max(
                        (item.power_w for item in source),
                        default=None,
                    ),
                )
            )

    return tuple(windows)
