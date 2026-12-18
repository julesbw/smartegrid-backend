"""Validation helpers for analytical inputs.

The helpers preserve the current naive measurement timestamps.  In
particular, they never pass ``utc=True`` to pandas and never localize a
historical timestamp implicitly.
"""

from __future__ import annotations

from datetime import datetime
from numbers import Real
from typing import Iterable

import math
import numpy as np
import pandas as pd

from app.schemas.telemetry import TelemetryReading


def finite_number(value: object) -> bool:
    return (
        isinstance(value, Real)
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def require_naive_datetime(value: datetime, field_name: str = "timestamp") -> datetime:
    """Return ``value`` unchanged, rejecting unknown timezone semantics."""

    if not isinstance(value, datetime):
        raise ValueError(f"{field_name} must be a datetime")

    if value.tzinfo is not None and value.utcoffset() is not None:
        raise ValueError(
            f"Timezone-aware {field_name} values require an explicit timezone policy"
        )

    return value


def validate_request_range(start: datetime, end: datetime) -> None:
    require_naive_datetime(start, "start")
    require_naive_datetime(end, "end")
    if start >= end:
        raise ValueError("Analysis start must be before end")


def validate_readings(
    readings: Iterable[TelemetryReading],
    meter_ids: Iterable[str] | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> tuple[TelemetryReading, ...]:
    """Validate scope and timestamp semantics without normalizing timestamps."""

    materialized = tuple(readings)
    requested_meters = set(meter_ids or ())

    if start is not None:
        require_naive_datetime(start, "start")
    if end is not None:
        require_naive_datetime(end, "end")
    if start is not None and end is not None:
        validate_request_range(start, end)

    seen: set[tuple[str, datetime]] = set()
    for reading in materialized:
        require_naive_datetime(reading.timestamp)

        if requested_meters and reading.meter_id not in requested_meters:
            raise ValueError(
                f"Reading meter {reading.meter_id!r} is outside the analysis scope"
            )

        if start is not None and reading.timestamp < start:
            raise ValueError("Reading starts before the analysis range")
        if end is not None and reading.timestamp >= end:
            raise ValueError("Reading starts at or after the analysis range end")

        key = (reading.meter_id, reading.timestamp)
        if key in seen:
            raise ValueError(
                f"Duplicate measurement observation: {reading.meter_id} {reading.timestamp}"
            )
        seen.add(key)

        if reading.interval_seconds <= 0:
            raise ValueError("Measurement interval must be positive")

    return materialized


def validate_required_columns(
    data: pd.DataFrame,
    required_columns: Iterable[str],
) -> None:
    if not isinstance(data, pd.DataFrame) or not data.columns.is_unique:
        raise ValueError("Expected a DataFrame with unique columns")

    missing = [
        column for column in required_columns if column not in data.columns
    ]
    if missing:
        raise ValueError(f"Missing columns: {missing}")


def validate_timestamps(data: pd.DataFrame) -> pd.DataFrame:
    """Parse timestamps without assigning a timezone."""

    validate_required_columns(data, ["timestamp"])
    result = data.copy()

    try:
        parsed = pd.to_datetime(
            result["timestamp"],
            errors="coerce",
            format="ISO8601",
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid timestamps") from exc

    if parsed.isna().any():
        raise ValueError("Invalid timestamps")

    for value in parsed:
        if isinstance(value, (datetime, pd.Timestamp)):
            if value.tzinfo is not None and value.utcoffset() is not None:
                raise ValueError(
                    "Timezone-aware measurement timestamps require an explicit policy"
                )

    result["timestamp"] = parsed
    return result


def validate_numeric_columns(
    data: pd.DataFrame,
    columns: Iterable[str],
    allow_negative: bool = False,
) -> None:
    columns = tuple(columns)
    validate_required_columns(data, columns)

    for column in columns:
        values = data[column]
        if not pd.api.types.is_numeric_dtype(values):
            raise ValueError(f"Non-numeric column: {column}")
        if pd.api.types.is_bool_dtype(values):
            raise ValueError(f"Boolean values in numeric column: {column}")
        if values.isna().any():
            raise ValueError(f"Missing values in {column}")
        if not np.isfinite(values).all():
            raise ValueError(f"Non-finite values in {column}")
        if not allow_negative and (values < 0).any():
            raise ValueError(f"Negative values in {column}")


def filter_valid_readings(data: pd.DataFrame) -> pd.DataFrame:
    """Filter an optional validation column without requiring it for raw data."""

    validate_required_columns(data, [])
    if "is_valid" not in data.columns:
        return data.copy()

    if not pd.api.types.is_bool_dtype(data["is_valid"]):
        raise ValueError("is_valid must contain boolean values")

    return data.loc[data["is_valid"].fillna(False)].copy()


def prepare_dataframe(
    data: pd.DataFrame,
    required_columns: Iterable[str],
    numeric_columns: Iterable[str] = (),
    allow_empty: bool = True,
) -> pd.DataFrame:
    """Validate an analytical frame while preserving missing context."""

    validate_required_columns(data, required_columns)
    result = filter_valid_readings(data)
    if not allow_empty and result.empty:
        raise ValueError("No readings available")

    if "timestamp" in result.columns:
        result = validate_timestamps(result)
    validate_numeric_columns(result, numeric_columns)
    return result


def telemetry_to_dataframe(
    readings: Iterable[TelemetryReading],
) -> pd.DataFrame:
    """Convert validated records while retaining every model field."""

    materialized = tuple(readings)
    if not materialized:
        return pd.DataFrame()

    validate_readings(materialized)
    return pd.DataFrame(
        [reading.model_dump(mode="python") for reading in materialized]
    )
