"""Validation for the hourly AI input contract."""

from __future__ import annotations

from datetime import datetime

import numpy as np
import pandas as pd


def require_naive_timestamps(data: pd.DataFrame) -> pd.DataFrame:
    if "timestamp" not in data.columns:
        raise ValueError("Missing column: timestamp")

    result = data.copy()
    try:
        parsed = pd.to_datetime(
            result["timestamp"],
            errors="raise",
            format="ISO8601",
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid AI timestamps") from exc

    for value in parsed:
        if isinstance(value, (datetime, pd.Timestamp)):
            if value.tzinfo is not None and value.utcoffset() is not None:
                raise ValueError(
                    "Timezone-aware historical timestamps require an explicit policy"
                )

    result["timestamp"] = parsed
    return result


def validate_hourly_input(data: pd.DataFrame) -> pd.DataFrame:
    required = {"timestamp", "energy_kwh", "occupied"}
    missing = sorted(required - set(data.columns))
    if missing:
        raise ValueError(f"Missing AI columns: {missing}")
    if data.empty:
        raise ValueError("AI dataset cannot be empty")

    result = require_naive_timestamps(data)
    if result[list(required)].isnull().any().any():
        raise ValueError("Required AI fields contain missing values")

    result["energy_kwh"] = pd.to_numeric(
        result["energy_kwh"],
        errors="raise",
    )
    if not np.isfinite(result["energy_kwh"]).all():
        raise ValueError("AI energy values must be finite")
    if (result["energy_kwh"] < 0).any():
        raise ValueError("AI energy cannot be negative")

    if not result["occupied"].map(
        lambda value: isinstance(value, (bool, np.bool_))
    ).all():
        raise ValueError("AI occupied values must be boolean")

    if result["timestamp"].duplicated().any():
        raise ValueError("Duplicate hourly AI timestamps detected")
    if (result["timestamp"] != result["timestamp"].dt.floor("h")).any():
        raise ValueError("AI readings must start on the hour")

    return result.sort_values("timestamp").reset_index(drop=True)
