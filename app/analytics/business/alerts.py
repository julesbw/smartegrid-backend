"""Threshold alerts, kept separate from AI anomaly results."""

from __future__ import annotations

from decimal import Decimal
from hashlib import sha256

import pandas as pd

from app.analytics.business.types import ThresholdAlert
from app.analytics.business.validation import (
    finite_number,
    prepare_dataframe,
    validate_numeric_columns,
)


def check_threshold(value: float, threshold: float) -> bool:
    if not finite_number(value):
        raise ValueError("Invalid measured value")
    if not finite_number(threshold) or threshold <= 0:
        raise ValueError("Invalid threshold")
    return value > threshold


def calculate_exceedance(value: float, threshold: float) -> float:
    if not check_threshold(value, threshold):
        return 0.0
    return float(
        (Decimal(str(value)) - Decimal(str(threshold)))
        * 100
        / Decimal(str(threshold))
    )


def classify_severity(exceedance: float) -> str:
    if not finite_number(exceedance) or exceedance < 0:
        raise ValueError("Invalid exceedance")
    if exceedance >= 50:
        return "high"
    if exceedance >= 20:
        return "medium"
    return "low"


def deterministic_alert_id(
    meter_id: str,
    timestamp,
    metric: str,
) -> str:
    value = f"{meter_id}|{timestamp.isoformat()}|{metric}"
    return sha256(value.encode("utf-8")).hexdigest()


def detect_threshold_alerts(
    data: pd.DataFrame,
    thresholds: dict[str, float],
) -> tuple[ThresholdAlert, ...]:
    frame = prepare_dataframe(
        data,
        required_columns=["meter_id", "timestamp"],
    )
    alerts: list[ThresholdAlert] = []

    for metric, threshold in thresholds.items():
        if not finite_number(threshold) or threshold <= 0:
            raise ValueError("Invalid threshold")
        validate_numeric_columns(frame, [metric], allow_negative=True)

        for row in frame.loc[frame[metric] > threshold].itertuples(index=False):
            values = row._asdict()
            value = float(values[metric])
            exceedance = calculate_exceedance(value, threshold)
            timestamp = values["timestamp"]
            alerts.append(
                ThresholdAlert(
                    alert_id=deterministic_alert_id(
                        str(values["meter_id"]), timestamp, metric
                    ),
                    meter_id=str(values["meter_id"]),
                    timestamp=timestamp,
                    metric=metric,
                    measured_value=value,
                    threshold=float(threshold),
                    exceedance_percentage=exceedance,
                    severity=classify_severity(exceedance),
                )
            )

    return tuple(alerts)


def calculate_alert_summary(alerts: tuple[ThresholdAlert, ...]) -> dict[str, int]:
    return {
        "total_alerts": len(alerts),
        "low_severity": sum(alert.severity == "low" for alert in alerts),
        "medium_severity": sum(alert.severity == "medium" for alert in alerts),
        "high_severity": sum(alert.severity == "high" for alert in alerts),
        "notifications_sent": sum(alert.notification_sent for alert in alerts),
    }
