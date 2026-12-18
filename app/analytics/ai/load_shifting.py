"""Flexible-load shifting simulation."""

from __future__ import annotations

import pandas as pd


def recommend_load_shifting(
    hourly_profile: pd.DataFrame,
    flexible_load: float = 1.0,
) -> dict | None:
    if flexible_load <= 0:
        raise ValueError("Flexible load must be positive")

    peak_hours = hourly_profile.loc[
        hourly_profile["classification"] == "PEAK"
    ]
    low_hours = hourly_profile.loc[
        hourly_profile["classification"] == "LOW"
    ]
    if peak_hours.empty or low_hours.empty:
        return None

    original_peak = hourly_profile["median_kwh"].max()
    best_option = None
    best_reduction = 0.0
    for peak_index, peak in peak_hours.iterrows():
        for low_index, low in low_hours.iterrows():
            if peak["median_kwh"] < flexible_load:
                continue
            simulated = hourly_profile.copy()
            simulated.at[peak_index, "median_kwh"] -= flexible_load
            simulated.at[low_index, "median_kwh"] += flexible_load
            new_peak = simulated["median_kwh"].max()
            reduction = original_peak - new_peak
            if reduction > best_reduction:
                best_reduction = reduction
                percentage = reduction / original_peak * 100
                best_option = {
                    "from_hour": int(peak["hour"]),
                    "to_hour": int(low["hour"]),
                    "shifted_kwh": float(flexible_load),
                    "original_peak": round(float(original_peak), 2),
                    "new_peak": round(float(new_peak), 2),
                    "peak_reduction": round(float(reduction), 2),
                    "reduction_percentage": round(float(percentage), 2),
                    "recommendation": (
                        f"Consider shifting {flexible_load} kWh of flexible "
                        f"consumption from {int(peak['hour']):02d}:00 to "
                        f"{int(low['hour']):02d}:00."
                    ),
                }
    return best_option
