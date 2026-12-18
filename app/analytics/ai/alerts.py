"""AI-specific alert generation with stable internal identities."""

from __future__ import annotations

from hashlib import sha256

import pandas as pd

from app.analytics.ai.types import AIAlertRecord


def _stable_id(
    meter_id: str,
    alert_type: str,
    timestamp,
    discriminator: str = "",
) -> str:
    value = "|".join(
        [meter_id, alert_type, timestamp.isoformat(), discriminator]
    )
    return sha256(value.encode("utf-8")).hexdigest()


def generate_alert_records(
    results: pd.DataFrame,
    meter_id: str,
) -> tuple[AIAlertRecord, ...]:
    ordered = results.copy().sort_values("timestamp")
    records: list[AIAlertRecord] = []

    spikes = ordered[
        ordered["abnormal_spike"]
        & ~ordered["wastage"]
    ]
    for _, row in spikes.iterrows():
        timestamp = row["timestamp"]
        severity = "HIGH" if row["energy_change"] >= 5 else "MEDIUM"
        alert_type = "abnormal_spike"
        records.append(
            AIAlertRecord(
                alert_id=_stable_id(meter_id, alert_type, timestamp),
                meter_id=meter_id,
                alert_type=alert_type,
                severity=severity,
                timestamp=timestamp,
                message=(
                    f"Energy consumption increased from "
                    f"{row['previous_usage']:.2f} kWh to "
                    f"{row['energy_kwh']:.2f} kWh."
                ),
                action="Investigate equipment operating during this period.",
            )
        )

    wastage = ordered[ordered["wastage"]]
    for event_id, group in wastage.groupby("wastage_event"):
        start_time = group["timestamp"].min()
        end_time = group["timestamp"].max() + pd.Timedelta(hours=1)
        duration = len(group)
        wasted_energy = group["wasted_kwh"].sum()
        alert_type = "potential_energy_wastage"
        records.append(
            AIAlertRecord(
                alert_id=_stable_id(
                    meter_id,
                    alert_type,
                    start_time,
                    str(event_id),
                ),
                meter_id=meter_id,
                alert_type=alert_type,
                severity="MEDIUM",
                timestamp=start_time,
                message=(
                    f"Unusual energy consumption continued for {duration} hours "
                    f"while unoccupied. Potential wastage: {wasted_energy:.2f} kWh."
                ),
                action=(
                    "Review equipment schedules and unnecessary overnight "
                    "consumption."
                ),
            )
        )

    other_anomalies = ordered[
        ordered["anomaly"]
        & ~ordered["abnormal_spike"]
        & ~ordered["wastage"]
    ]
    for _, row in other_anomalies.iterrows():
        timestamp = row["timestamp"]
        alert_type = "unusual_consumption"
        records.append(
            AIAlertRecord(
                alert_id=_stable_id(meter_id, alert_type, timestamp),
                meter_id=meter_id,
                alert_type=alert_type,
                severity="LOW",
                timestamp=timestamp,
                message=(
                    f"Consumption of {row['energy_kwh']:.2f} kWh exceeded the "
                    f"expected baseline of {row['baseline']:.2f} kWh."
                ),
                action="Review energy usage during this period.",
            )
        )

    return tuple(
        sorted(records, key=lambda item: (item.timestamp, item.alert_type, item.alert_id))
    )
