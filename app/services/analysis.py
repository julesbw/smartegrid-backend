"""Interval-level threshold analysis for recorded and streamed telemetry."""
import pandas as pd

from app.services.alert_manager import AlertManager
from app.services.alerts import detect_alerts
from app.services.carbon import calculate_carbon_summary
from app.services.cost import calculate_cost_summary
from app.services.energy import calculate_energy_summary, get_valid_readings
from app.services.validation import validate_non_empty, validate_required_columns


def analyze(data: pd.DataFrame, recorded: bool = True) -> dict:
    validate_required_columns(data, ["meter_id", "timestamp"])
    rows = get_valid_readings(data)
    validate_non_empty(rows)
    energy = calculate_energy_summary(rows)
    cost = calculate_cost_summary(rows, use_dataset_tariffs=recorded)
    carbon = calculate_carbon_summary(rows, 0.074)
    manager = AlertManager()
    events = manager.process_alerts(detect_alerts(rows, {"energy_kwh": 2.0, "power_w": 5000}))
    intervals = {(event["meter_id"], event["timestamp"]) for event in events}

    advice = []
    if events:
        worst = max(events, key=lambda event: event["exceedance_percentage"])
        advice.append(
            f"Review equipment on {worst['meter_id']} at {worst['timestamp']}. "
            f"{worst['message']}. Stagger simultaneous appliance starts."
        )
    if recorded:
        peak = rows.loc[rows.tariff_band == "peak", "tariff_rate_eur_per_kwh"]
        off = rows.loc[rows.tariff_band == "off_peak", "tariff_rate_eur_per_kwh"]
        cheaper = not peak.empty and not off.empty and peak.min() > off.max()
    else:
        cheaper = True  # Default weekday rates are 0.25 and 0.18 EUR/kWh.
    if cheaper and cost["peak_energy_kwh"] > 0:
        advice.append(
            f"Review {cost['peak_energy_kwh']:.2f} kWh of peak grid imports. "
            "Schedule flexible loads during cheaper off-peak hours."
        )
    return {
        "reading_count": len(rows),
        "energy": energy,
        "cost": cost,
        "carbon": carbon,
        "energy_by_meter_kwh": rows.groupby("meter_id").energy_kwh.sum().to_dict(),
        "anomaly_count": len(intervals),
        "alerts": events,
        "alert_summary": manager.get_summary(),
        "recommendations": advice,
    }
