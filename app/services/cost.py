
import pandas as pd
from app.services.validation import validate_numeric_columns, validate_required_columns, validate_timestamps
from app.services.validation import finite_number

from app.services.energy import get_valid_readings


def calculate_cost_summary(
    data: pd.DataFrame,
    peak_rate: float = 0.25,
    off_peak_rate: float = 0.18,
    weekend_rate: float = 0.20,
    export_rate: float = 0.0,
    peak_start: int = 7,
    peak_end: int = 22,
    timezone: str = "Europe/Paris",
    use_dataset_tariffs: bool = True
) -> dict:

    valid_data = get_valid_readings(data).copy()

    validate_numeric_columns(valid_data, ["energy_kwh", "grid_import_kwh", "grid_export_kwh"])
    if use_dataset_tariffs:
        validate_required_columns(valid_data, ["tariff_band"])
        validate_numeric_columns(valid_data, ["tariff_rate_eur_per_kwh"])
    else:
        validate_required_columns(valid_data, ["timestamp"])
    rates = [
        peak_rate,
        off_peak_rate,
        weekend_rate,
        export_rate
    ]

    if any(not finite_number(r) or r < 0 for r in rates):
        raise ValueError("Invalid electricity tariff")

    if use_dataset_tariffs:

        # Use the tariffs recorded in the dataset
        valid_data["rate"] = (
            valid_data["tariff_rate_eur_per_kwh"]
        )

        valid_data["band"] = valid_data["tariff_band"]

    else:

        # Apply configurable tariffs
        if (type(peak_start) is not int or type(peak_end) is not int
                or not 0 <= peak_start < peak_end <= 24):
            raise ValueError("Invalid peak schedule")

        if not isinstance(timezone, str) or not timezone:
            raise ValueError("Invalid tariff timezone")
        try:
            local = validate_timestamps(valid_data)["timestamp"].dt.tz_convert(timezone)
        except KeyError as exc:
            raise ValueError("Unknown tariff timezone") from exc
        hour = local.dt.hour
        weekday = local.dt.day_of_week

        weekend_mask = weekday >= 5

        peak_mask = (
            (hour >= peak_start) &
            (hour < peak_end) &
            (~weekend_mask)
        )

        valid_data["band"] = "off_peak"
        valid_data["rate"] = float(off_peak_rate)

        valid_data.loc[peak_mask, "band"] = "peak"
        valid_data.loc[peak_mask, "rate"] = peak_rate

        valid_data.loc[weekend_mask, "band"] = "weekend"
        valid_data.loc[weekend_mask, "rate"] = weekend_rate

    # Validate selected tariffs
    if not valid_data["rate"].map(
        lambda r: finite_number(r) and r >= 0
    ).all():
        raise ValueError("Invalid tariff rates")

    if not valid_data["band"].isin(
        ["peak", "off_peak", "weekend"]
    ).all():
        raise ValueError("Invalid tariff band")

    # Calculate cost per reading
    valid_data["theoretical_cost"] = (
        valid_data["energy_kwh"] *
        valid_data["rate"]
    )

    valid_data["grid_cost"] = (
        valid_data["grid_import_kwh"] *
        valid_data["rate"]
    )

    # Separate tariff bands
    peak_data = valid_data[
        valid_data["band"] == "peak"
    ]

    off_peak_data = valid_data[
        valid_data["band"] == "off_peak"
    ]

    weekend_data = valid_data[
        valid_data["band"] == "weekend"
    ]

    # Calculate costs by tariff band
    peak_cost = float(peak_data["grid_cost"].sum())

    off_peak_cost = float(
        off_peak_data["grid_cost"].sum()
    )

    weekend_cost = float(
        weekend_data["grid_cost"].sum()
    )

    total_cost = peak_cost + off_peak_cost + weekend_cost

    theoretical_cost = float(
        valid_data["theoretical_cost"].sum()
    )

    # Calculate estimated savings
    energy_savings = theoretical_cost - total_cost

    savings_percentage = (
        energy_savings / theoretical_cost * 100
        if theoretical_cost > 0 else 0.0
    )

    # Calculate export revenue
    export_revenue = float(
        valid_data["grid_export_kwh"].sum()
    ) * export_rate

    net_cost = total_cost - export_revenue

    return {
        "peak_energy_kwh": float(
            peak_data["grid_import_kwh"].sum()
        ),
        "off_peak_energy_kwh": float(
            off_peak_data["grid_import_kwh"].sum()
        ),
        "weekend_energy_kwh": float(
            weekend_data["grid_import_kwh"].sum()
        ),
        "peak_cost_eur": peak_cost,
        "off_peak_cost_eur": off_peak_cost,
        "weekend_cost_eur": weekend_cost,
        "total_cost_eur": total_cost,
        "theoretical_cost_eur": theoretical_cost,
        "energy_savings_eur": energy_savings,
        "savings_percentage": savings_percentage,
        "export_revenue_eur": export_revenue,
        "net_cost_eur": net_cost
    }
