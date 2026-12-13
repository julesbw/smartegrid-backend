
import pandas as pd


def get_valid_readings(data: pd.DataFrame) -> pd.DataFrame:
    if "is_valid" in data.columns:
        return data[data["is_valid"] == True]

    return data


def calculate_total_energy(data: pd.DataFrame) -> float:
    valid_data = get_valid_readings(data)
    return float(valid_data["energy_kwh"].sum())


def calculate_solar_generation(data: pd.DataFrame) -> float:
    valid_data = get_valid_readings(data)
    return float(valid_data["solar_generation_kwh"].sum())


def calculate_grid_import(data: pd.DataFrame) -> float:
    valid_data = get_valid_readings(data)
    return float(valid_data["grid_import_kwh"].sum())


def calculate_grid_export(data: pd.DataFrame) -> float:
    valid_data = get_valid_readings(data)
    return float(valid_data["grid_export_kwh"].sum())


def calculate_battery_charge(data: pd.DataFrame) -> float:
    valid_data = get_valid_readings(data)
    return float(valid_data["battery_charge_kwh"].sum())


def calculate_battery_discharge(data: pd.DataFrame) -> float:
    valid_data = get_valid_readings(data)
    return float(valid_data["battery_discharge_kwh"].sum())


def calculate_net_grid_energy(data: pd.DataFrame) -> float:
    return calculate_grid_import(data) - calculate_grid_export(data)


def calculate_energy_summary(data: pd.DataFrame) -> dict:
    return {
        "total_energy_kwh": calculate_total_energy(data),
        "solar_generation_kwh": calculate_solar_generation(data),
        "grid_import_kwh": calculate_grid_import(data),
        "grid_export_kwh": calculate_grid_export(data),
        "battery_charge_kwh": calculate_battery_charge(data),
        "battery_discharge_kwh": calculate_battery_discharge(data),
        "net_grid_energy_kwh": calculate_net_grid_energy(data)
    }
