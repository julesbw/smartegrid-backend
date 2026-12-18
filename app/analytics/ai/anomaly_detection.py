"""Causal rolling-statistics anomaly detection from the approved AI source."""

from __future__ import annotations

import numpy as np
import pandas as pd


def detect_anomalies(data: pd.DataFrame) -> pd.DataFrame:
    result = data.copy().sort_values("timestamp").reset_index(drop=True)
    result["hour"] = result["timestamp"].dt.hour
    result["baseline"] = np.nan
    result["threshold"] = np.nan
    result["anomaly"] = False

    # Each current observation is compared only with prior observations in the
    # same hour/occupancy group. Future rows cannot alter this baseline.
    groups = result.groupby(["hour", "occupied"], sort=True)
    for _, group in groups:
        history: list[float] = []
        for index, row in group.iterrows():
            current_usage = row["energy_kwh"]
            if len(history) >= 3:
                previous = history[-14:]
                median = np.median(previous)
                mad = np.median(np.abs(np.asarray(previous) - median))
                threshold = median + max(3 * mad, 0.5 * median, 0.5)
                result.at[index, "baseline"] = round(median, 2)
                result.at[index, "threshold"] = round(threshold, 2)
                if current_usage > threshold:
                    result.at[index, "anomaly"] = True
            history.append(current_usage)

    return result
