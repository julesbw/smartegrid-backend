"""Period variance calculations adapted from Stage 3B."""

from __future__ import annotations

from typing import Mapping

import pandas as pd

from app.analytics.business.carbon import calculate_carbon_analysis
from app.analytics.business.cost import calculate_cost_analysis
from app.analytics.business.energy import calculate_energy_summary
from app.analytics.business.providers import CarbonProvider, TariffProvider
from app.analytics.business.validation import finite_number
from app.analytics.business.types import PeriodVariance


def calculate_absolute_variance(current: float, previous: float) -> float:
    if not finite_number(current) or not finite_number(previous):
        raise ValueError("Invalid input values")
    return current - previous


def calculate_percentage_variance(
    current: float,
    previous: float,
) -> float | None:
    difference = calculate_absolute_variance(current, previous)
    if previous <= 0:
        return None
    return difference / previous * 100


def calculate_variance(current: float, previous: float) -> PeriodVariance:
    absolute = calculate_absolute_variance(current, previous)
    percentage = calculate_percentage_variance(current, previous)
    if absolute > 0:
        trend = "increase"
    elif absolute < 0:
        trend = "decrease"
    else:
        trend = "stable"
    return PeriodVariance(
        previous_value=previous,
        current_value=current,
        absolute_variance=absolute,
        percentage_variance=percentage,
        trend=trend,
    )


def compare_metric_maps(
    current: Mapping[str, float],
    previous: Mapping[str, float],
) -> dict[str, PeriodVariance]:
    """Compare already-calculated metrics without choosing domain defaults."""

    if set(current) != set(previous):
        raise ValueError("Current and previous metric sets must match")
    return {
        metric: calculate_variance(current[metric], previous[metric])
        for metric in current
    }


def compare_periods(
    current_data: pd.DataFrame,
    previous_data: pd.DataFrame,
    tariff_provider: TariffProvider | None = None,
    carbon_provider: CarbonProvider | None = None,
) -> dict[str, PeriodVariance]:
    """Compare periods without selecting tariff or carbon defaults.

    Energy and grid-import comparisons are always available. Cost and carbon
    metrics are included only when both periods have the required explicit
    context.
    """

    current_energy = calculate_energy_summary(current_data)
    previous_energy = calculate_energy_summary(previous_data)
    current_metrics = {
        "energy_consumption": current_energy["total_energy_kwh"],
        "grid_import": current_energy["grid_import_kwh"],
    }
    previous_metrics = {
        "energy_consumption": previous_energy["total_energy_kwh"],
        "grid_import": previous_energy["grid_import_kwh"],
    }

    if tariff_provider is not None:
        current_cost = calculate_cost_analysis(current_data, tariff_provider)
        previous_cost = calculate_cost_analysis(previous_data, tariff_provider)
        if current_cost is not None and previous_cost is not None:
            current_metrics["electricity_cost"] = current_cost.total_cost_eur
            previous_metrics["electricity_cost"] = previous_cost.total_cost_eur

    if carbon_provider is not None:
        current_carbon = calculate_carbon_analysis(current_data, carbon_provider)
        previous_carbon = calculate_carbon_analysis(previous_data, carbon_provider)
        if current_carbon is not None and previous_carbon is not None:
            current_metrics["carbon_emissions"] = (
                current_carbon.carbon_emissions_kg_co2e
            )
            previous_metrics["carbon_emissions"] = (
                previous_carbon.carbon_emissions_kg_co2e
            )

    return compare_metric_maps(current_metrics, previous_metrics)
