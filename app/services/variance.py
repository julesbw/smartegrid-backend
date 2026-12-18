
from app.services.validation import finite_number
import pandas as pd

from app.services.energy import (
    calculate_total_energy,
    calculate_grid_import
)

from app.services.cost import calculate_cost_summary

from app.services.carbon import calculate_carbon_emissions


def calculate_absolute_variance(
    current: float,
    previous: float
) -> float:

    if not finite_number(current) or not finite_number(previous):
        raise ValueError("Invalid input values")

    return current - previous


def calculate_percentage_variance(
    current: float,
    previous: float
) -> float | None:

    difference = calculate_absolute_variance(
        current,
        previous
    )

    if previous <= 0:
        return None

    return difference / previous * 100


def calculate_variance_summary(
    current: float,
    previous: float
) -> dict:

    absolute_variance = calculate_absolute_variance(
        current,
        previous
    )

    percentage_variance = calculate_percentage_variance(
        current,
        previous
    )

    if absolute_variance > 0:
        trend = "increase"

    elif absolute_variance < 0:
        trend = "decrease"

    else:
        trend = "stable"

    return {
        "previous_value": previous,
        "current_value": current,
        "absolute_variance": absolute_variance,
        "percentage_variance": percentage_variance,
        "trend": trend
    }


def compare_periods(
    current_data: pd.DataFrame,
    previous_data: pd.DataFrame,
    emission_factor: float = 0.074
) -> dict:

    # Energy consumption
    current_energy = calculate_total_energy(current_data)
    previous_energy = calculate_total_energy(previous_data)

    # Grid import
    current_import = calculate_grid_import(current_data)
    previous_import = calculate_grid_import(previous_data)

    # Electricity costs
    current_cost = calculate_cost_summary(current_data)
    previous_cost = calculate_cost_summary(previous_data)

    # Carbon emissions
    current_carbon = calculate_carbon_emissions(
        current_data,
        emission_factor
    )

    previous_carbon = calculate_carbon_emissions(
        previous_data,
        emission_factor
    )

    return {
        "energy_consumption": calculate_variance_summary(
            current_energy,
            previous_energy
        ),

        "grid_import": calculate_variance_summary(
            current_import,
            previous_import
        ),

        "electricity_cost": calculate_variance_summary(
            current_cost["total_cost_eur"],
            previous_cost["total_cost_eur"]
        ),

        "carbon_emissions": calculate_variance_summary(
            current_carbon,
            previous_carbon
        )
    }
