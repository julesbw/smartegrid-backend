"""Chronology-aware spike detection."""

from __future__ import annotations

import numpy as np
import pandas as pd


def detect_spikes(data: pd.DataFrame) -> pd.DataFrame:
    result = data.copy().sort_values("timestamp").reset_index(drop=True)
    result["previous_usage"] = result["energy_kwh"].shift(1)
    result["energy_change"] = result["energy_kwh"] - result["previous_usage"]
    result["percentage_change"] = (
        result["energy_change"]
        / result["previous_usage"].replace(0, np.nan)
    ) * 100

    # Actual timestamp spacing is used. Missing hours cannot become adjacent
    # synthetic observations merely because rows are adjacent in the frame.
    consecutive = result["timestamp"].diff() == pd.Timedelta(hours=1)
    same_occupancy = result["occupied"] == result["occupied"].shift(1)
    result["spike"] = (
        consecutive
        & same_occupancy
        & (result["energy_change"] >= 2.0)
        & (
            (result["percentage_change"] >= 100)
            | (result["previous_usage"] == 0)
        )
    )
    result["abnormal_spike"] = result["spike"] & result["anomaly"]
    result["normal_peak"] = (
        result["spike"]
        & ~result["anomaly"]
        & result["baseline"].notna()
    )
    result["percentage_change"] = result["percentage_change"].round(2)
    result["energy_change"] = result["energy_change"].round(2)
    return result
