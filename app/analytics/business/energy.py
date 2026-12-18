"""Energy calculations adapted from Daniela's Stage 3B implementation."""

from __future__ import annotations

from math import fsum
from typing import Iterable

import pandas as pd

from app.analytics.business.types import AggregatedWindow
from app.analytics.business.validation import (
    prepare_dataframe,
    telemetry_to_dataframe,
)
from app.contracts.analytics import EnergyAnalysis
from app.schemas.telemetry import TelemetryReading


_ENERGY_COLUMNS = (
    "energy_kwh",
    "solar_generation_kwh",
    "grid_import_kwh",
    "grid_export_kwh",
    "battery_charge_kwh",
    "battery_discharge_kwh",
)


def _frame(data: pd.DataFrame | Iterable[TelemetryReading]) -> pd.DataFrame:
    if isinstance(data, pd.DataFrame):
        return data
    return telemetry_to_dataframe(data)


def calculate_energy_summary(
    data: pd.DataFrame | Iterable[TelemetryReading],
) -> dict[str, float]:
    frame = prepare_dataframe(
        _frame(data),
        required_columns=_ENERGY_COLUMNS,
        numeric_columns=_ENERGY_COLUMNS,
    )
    totals = {
        column: float(frame[column].sum()) for column in _ENERGY_COLUMNS
    }
    return {
        "total_energy_kwh": totals["energy_kwh"],
        "solar_generation_kwh": totals["solar_generation_kwh"],
        "grid_import_kwh": totals["grid_import_kwh"],
        "grid_export_kwh": totals["grid_export_kwh"],
        "battery_charge_kwh": totals["battery_charge_kwh"],
        "battery_discharge_kwh": totals["battery_discharge_kwh"],
        "net_grid_energy_kwh": (
            totals["grid_import_kwh"] - totals["grid_export_kwh"]
        ),
    }


def calculate_energy_analysis(
    data: pd.DataFrame | Iterable[TelemetryReading],
) -> EnergyAnalysis:
    summary = calculate_energy_summary(data)
    return EnergyAnalysis(**summary)


def calculate_window_energy(window: AggregatedWindow) -> EnergyAnalysis:
    return EnergyAnalysis(
        total_energy_kwh=window.total_energy_kwh,
        solar_generation_kwh=window.solar_generation_kwh,
        grid_import_kwh=window.grid_import_kwh,
        grid_export_kwh=window.grid_export_kwh,
        battery_charge_kwh=window.battery_charge_kwh,
        battery_discharge_kwh=window.battery_discharge_kwh,
        net_grid_energy_kwh=window.net_grid_energy_kwh,
    )


def calculate_total_energy(
    data: pd.DataFrame | Iterable[TelemetryReading],
) -> float:
    return calculate_energy_summary(data)["total_energy_kwh"]


def calculate_grid_import(
    data: pd.DataFrame | Iterable[TelemetryReading],
) -> float:
    return calculate_energy_summary(data)["grid_import_kwh"]


def calculate_grid_export(
    data: pd.DataFrame | Iterable[TelemetryReading],
) -> float:
    return calculate_energy_summary(data)["grid_export_kwh"]


def calculate_battery_flows(
    data: pd.DataFrame | Iterable[TelemetryReading],
) -> tuple[float, float]:
    summary = calculate_energy_summary(data)
    return (
        summary["battery_charge_kwh"],
        summary["battery_discharge_kwh"],
    )


def calculate_time_weighted_average_power(
    data: pd.DataFrame | Iterable[TelemetryReading],
) -> float | None:
    frame = prepare_dataframe(
        _frame(data),
        required_columns=["energy_kwh", "interval_seconds"],
        numeric_columns=["energy_kwh", "interval_seconds"],
    )
    duration = float(frame["interval_seconds"].sum())
    if duration <= 0:
        return None
    return float(frame["energy_kwh"].sum()) * 3_600_000 / duration


def calculate_observed_peak_power(
    data: pd.DataFrame | Iterable[TelemetryReading],
) -> float | None:
    frame = prepare_dataframe(
        _frame(data),
        required_columns=["power_w"],
        numeric_columns=["power_w"],
    )
    if frame.empty:
        return None
    return float(frame["power_w"].max())
