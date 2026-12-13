
import pandas as pd

from app.services.energy import get_valid_readings


def calculate_cost_summary(
    data: pd.DataFrame,
    peak_rate: float = 0.30,
    off_peak_rate: float = 0.15,
    export_rate: float = 0.08,
    peak_start: int = 8,
    peak_end: int = 22,
    timezone: str = "Europe/Paris"
) -> dict:

    valid_data = get_valid_readings(data).copy()

    valid_data["timestamp"] = pd.to_datetime(
        valid_data["timestamp"],
        utc=True
    ).dt.tz_convert(timezone)

    valid_data["hour"] = valid_data["timestamp"].dt.hour

    # Identify peak hours
    peak_mask = (
        (valid_data["hour"] >= peak_start) &
        (valid_data["hour"] < peak_end)
    )

    # Separate peak and off-peak readings
    peak_data = valid_data[peak_mask]
    off_peak_data = valid_data[~peak_mask]

    # Calculate imported energy
    peak_energy = float(
        peak_data["grid_import_kwh"].sum()
    )

    off_peak_energy = float(
        off_peak_data["grid_import_kwh"].sum()
    )

    # Calculate electricity costs
    peak_cost = peak_energy * peak_rate

    off_peak_cost = off_peak_energy * off_peak_rate

    total_cost = peak_cost + off_peak_cost

    # Calculate export revenue
    exported_energy = float(
        valid_data["grid_export_kwh"].sum()
    )

    export_revenue = exported_energy * export_rate

    # Calculate net electricity cost
    net_cost = total_cost - export_revenue

    return {
        "peak_energy_kwh": peak_energy,
        "off_peak_energy_kwh": off_peak_energy,
        "peak_cost_eur": peak_cost,
        "off_peak_cost_eur": off_peak_cost,
        "total_cost_eur": total_cost,
        "export_revenue_eur": export_revenue,
        "net_cost_eur": net_cost
    }
