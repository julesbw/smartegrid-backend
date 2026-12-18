import pandas as pd

from app.services.validation import (
    filter_valid_readings,
    remove_duplicate_readings,
    validate_numeric_columns,
    validate_timestamps,
)


def get_valid_readings(
    data: pd.DataFrame,
    require_validation: bool = False
) -> pd.DataFrame:

    result = filter_valid_readings(
        data,
        require_validation=require_validation
    )
    if {"meter_id", "timestamp"} <= set(result.columns):
        result = remove_duplicate_readings(validate_timestamps(result))
    return result


def _sum(data, column):
    readings = get_valid_readings(data)
    validate_numeric_columns(readings, [column])
    return float(readings[column].sum())


def calculate_total_energy(data: pd.DataFrame) -> float:
    return _sum(data, "energy_kwh")


def calculate_solar_generation(data: pd.DataFrame) -> float:
    return _sum(data, "solar_generation_kwh")


def calculate_grid_import(data: pd.DataFrame) -> float:
    return _sum(data, "grid_import_kwh")


def calculate_grid_export(data: pd.DataFrame) -> float:
    return _sum(data, "grid_export_kwh")


def calculate_battery_charge(data: pd.DataFrame) -> float:
    return _sum(data, "battery_charge_kwh")


def calculate_battery_discharge(data: pd.DataFrame) -> float:
    return _sum(data, "battery_discharge_kwh")


def calculate_net_grid_energy(data: pd.DataFrame) -> float:
    return calculate_grid_import(data) - calculate_grid_export(data)


def calculate_energy_summary(data: pd.DataFrame) -> dict:
    readings = get_valid_readings(data)
    columns = ["energy_kwh", "solar_generation_kwh", "grid_import_kwh",
               "grid_export_kwh", "battery_charge_kwh", "battery_discharge_kwh"]
    validate_numeric_columns(readings, columns)
    totals = {key: float(readings[key].sum()) for key in columns}
    totals["total_energy_kwh"] = totals.pop("energy_kwh")
    totals["net_grid_energy_kwh"] = totals["grid_import_kwh"] - totals["grid_export_kwh"]
    return totals
