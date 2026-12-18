from decimal import Decimal
from app.services.validation import finite_number
import pandas as pd
from app.services.validation import validate_numeric_columns, validate_required_columns

from app.services.energy import get_valid_readings


def check_threshold(
    value: float,
    threshold: float
) -> bool:

    if not finite_number(value):
        raise ValueError("Invalid measured value")

    if not finite_number(threshold) or threshold <= 0:
        raise ValueError("Invalid threshold")

    return value > threshold


def calculate_exceedance(
    value: float,
    threshold: float
) -> float:

    if not check_threshold(value, threshold):
        return 0.0

    # Preserve decimal boundaries such as 0.12 versus 0.10.
    limit = Decimal(str(threshold))
    return float((Decimal(str(value)) - limit) * 100 / limit)


def classify_severity(
    exceedance: float
) -> str:

    if not finite_number(exceedance) or exceedance < 0:
        raise ValueError("Invalid exceedance")

    if exceedance >= 50:
        return "high"

    elif exceedance >= 20:
        return "medium"

    else:
        return "low"


def create_alert(
    meter_id: str,
    timestamp: str,
    metric: str,
    value: float,
    threshold: float
) -> dict | None:

    if not check_threshold(value, threshold):
        return None

    exceedance = calculate_exceedance(
        value,
        threshold
    )

    severity = classify_severity(exceedance)

    return {
        "meter_id": meter_id,
        "timestamp": str(timestamp),
        "alert_type": f"high_{metric}",
        "metric": metric,
        "measured_value": value,
        "threshold": threshold,
        "exceedance_percentage": exceedance,
        "severity": severity,
        "status": "unread",
        "message": (
            f"{metric} exceeded the configured "
            f"threshold: {value:.4f} > {threshold:.4f}"
        )
    }


def detect_alerts(
    data: pd.DataFrame,
    thresholds: dict
) -> list:

    valid_data = get_valid_readings(data).copy()

    validate_required_columns(valid_data, ["meter_id", "timestamp"])
    alerts = []

    for metric, threshold in thresholds.items():

        if not finite_number(threshold) or threshold <= 0:
            raise ValueError("Invalid threshold")

        if metric not in valid_data.columns:
            raise ValueError(f"Unknown metric: {metric}")

        validate_numeric_columns(valid_data, [metric], allow_negative=True)
        exceeded = valid_data[
            valid_data[metric] > threshold
        ]

        for _, reading in exceeded.iterrows():

            alert = create_alert(
                meter_id=str(reading["meter_id"]),
                timestamp=reading["timestamp"],
                metric=metric,
                value=float(reading[metric]),
                threshold=threshold
            )

            if alert is not None:
                alerts.append(alert)

    return alerts


def calculate_alert_summary(alerts: list) -> dict:

    return {
        "total_alerts": len(alerts),

        "low_severity": sum(
            alert["severity"] == "low"
            for alert in alerts
        ),

        "medium_severity": sum(
            alert["severity"] == "medium"
            for alert in alerts
        ),

        "high_severity": sum(
            alert["severity"] == "high"
            for alert in alerts
        )
    }
