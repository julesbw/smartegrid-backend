"""Selective port of the approved SmartEGrid rules/statistics engine."""

from __future__ import annotations

import pandas as pd

from app.analytics.ai.alerts import generate_alert_records
from app.analytics.ai.anomaly_detection import detect_anomalies
from app.analytics.ai.load_shifting import recommend_load_shifting
from app.analytics.ai.peak_detection import detect_peak_hours
from app.analytics.ai.recommendations import generate_recommendations
from app.analytics.ai.spike_detection import detect_spikes
from app.analytics.ai.types import AIAnalysisMode, AIEngineOutput
from app.analytics.ai.validation import validate_hourly_input
from app.analytics.ai.wastage_detection import detect_wastage


def _empty_profile() -> pd.DataFrame:
    return pd.DataFrame(
        columns=["hour", "average_kwh", "median_kwh", "observations", "classification"]
    )


def analyze_hourly(
    energy_data,
    meter_id: str,
    flexible_load: float = 1.0,
    mode: AIAnalysisMode = AIAnalysisMode.RETROSPECTIVE_BATCH,
) -> AIEngineOutput:
    """Analyze complete hourly input without using source labels.

    Batch mode preserves all approved AI features. Live mode retains only
    chronological anomaly/spike decisions. Wastage grouping, peak profiles,
    load shifting, and recommendations are retrospective operations and are
    deliberately omitted from live output.
    """

    data = pd.DataFrame(energy_data).copy()
    results = validate_hourly_input(data)
    results = detect_anomalies(results)
    results = detect_spikes(results)

    if mode is AIAnalysisMode.RETROSPECTIVE_BATCH:
        results = detect_wastage(results)
        hourly_profile = detect_peak_hours(results)
        load_shift = recommend_load_shifting(
            hourly_profile,
            flexible_load=flexible_load,
        )
        recommendations = tuple(
            generate_recommendations(results, hourly_profile, load_shift)
        )
    else:
        # These columns keep alert and summary logic explicit without applying
        # retrospective look-ahead operations to live decisions.
        results["wastage"] = False
        results["wastage_event"] = pd.Series(
            pd.array([pd.NA] * len(results), dtype="Int64")
        )
        results["wasted_kwh"] = 0.0
        hourly_profile = _empty_profile()
        load_shift = None
        recommendations = ()

    alerts = generate_alert_records(results, meter_id)
    daily_trends = (
        results.groupby(results["timestamp"].dt.strftime("%Y-%m-%d"))["energy_kwh"]
        .sum()
        .round(2)
        .reset_index()
        .rename(columns={"timestamp": "date"})
    )

    # Keep the source result frame internal. The adapter maps only typed fields.
    return AIEngineOutput(
        results=results,
        hourly_profile=hourly_profile,
        daily_trends=daily_trends,
        load_shifting=load_shift,
        recommendations=recommendations,
        alerts=alerts,
    )
