"""Retrospective wastage episode detection."""

from __future__ import annotations

import pandas as pd


def detect_wastage(data: pd.DataFrame) -> pd.DataFrame:
    """Group sustained unoccupied anomalies in retrospective batch mode.

    This operation uses the complete result window to determine whether an
    event lasts at least two hours. It is intentionally not presented as a
    causal live prediction by the adapter.
    """

    result = data.copy().sort_values("timestamp").reset_index(drop=True)
    suspicious = (
        (result["occupied"] == False)
        & result["anomaly"]
        & result["baseline"].notna()
    )
    consecutive = result["timestamp"].diff() == pd.Timedelta(hours=1)
    new_event = (
        ~suspicious
        | ~consecutive
        | ~suspicious.shift(1, fill_value=False)
    )
    event_group = new_event.cumsum()
    duration = suspicious.groupby(event_group).transform("sum")
    result["wastage"] = suspicious & (duration >= 2)
    result["wastage_event"] = event_group.where(result["wastage"]).astype("Int64")
    result["wasted_kwh"] = 0.0
    result.loc[result["wastage"], "wasted_kwh"] = (
        result.loc[result["wastage"], "energy_kwh"]
        - result.loc[result["wastage"], "baseline"]
    ).clip(lower=0).round(2)
    return result
