"""Retrospective hourly peak classification."""

from __future__ import annotations

import pandas as pd


def detect_peak_hours(data: pd.DataFrame) -> pd.DataFrame:
    result = data.copy()
    result["hour"] = result["timestamp"].dt.hour
    valid = result[(result["occupied"] == True) & (~result["anomaly"])]
    profile = (
        valid.groupby("hour")["energy_kwh"]
        .agg(["mean", "median", "count"])
        .reset_index()
    )
    profile.columns = ["hour", "average_kwh", "median_kwh", "observations"]
    profile = profile.loc[profile["observations"] >= 3].copy()
    if profile.empty:
        profile["classification"] = pd.Series(dtype=str)
        return profile

    peak_threshold = profile["median_kwh"].quantile(0.70)
    low_threshold = profile["median_kwh"].quantile(0.30)
    profile["classification"] = "NORMAL"
    if peak_threshold > low_threshold:
        profile.loc[
            profile["median_kwh"] >= peak_threshold,
            "classification",
        ] = "PEAK"
        profile.loc[
            profile["median_kwh"] <= low_threshold,
            "classification",
        ] = "LOW"
    profile["average_kwh"] = profile["average_kwh"].round(2)
    profile["median_kwh"] = profile["median_kwh"].round(2)
    return profile
