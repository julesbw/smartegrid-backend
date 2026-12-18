
from app.services.validation import finite_number
import pandas as pd
from app.services.validation import validate_numeric_columns

from app.services.energy import (
    get_valid_readings,
    calculate_grid_import
)


def calculate_carbon_emissions(
    data: pd.DataFrame,
    emission_factor: float
) -> float:

    if not finite_number(emission_factor) or emission_factor < 0:
        raise ValueError("Invalid emission factor")

    grid_energy = calculate_grid_import(data)

    return float(grid_energy * emission_factor)


def calculate_dynamic_carbon_emissions(
    data: pd.DataFrame,
    factor_column: str = "emission_factor"
) -> float:

    valid_data = get_valid_readings(data)

    validate_numeric_columns(valid_data, ["grid_import_kwh", factor_column])
    factors = valid_data[factor_column]

    if not factors.map(
        lambda value: finite_number(value) and value >= 0
    ).all():
        raise ValueError("Invalid emission factors")

    emissions = (
        valid_data["grid_import_kwh"] * factors
    )

    return float(emissions.sum())


def calculate_reference_emissions(
    data: pd.DataFrame
) -> float:

    valid_data = get_valid_readings(data)

    validate_numeric_columns(valid_data, ["grid_emissions_kg_co2e"])
    return float(
        valid_data["grid_emissions_kg_co2e"].sum()
    )


def calculate_weighted_emission_factor(
    data: pd.DataFrame
) -> float:

    grid_energy = calculate_grid_import(data)

    if grid_energy == 0:
        raise ValueError("Grid import must be greater than zero")

    reference_emissions = calculate_reference_emissions(data)

    return reference_emissions / grid_energy


def calculate_carbon_summary(
    data: pd.DataFrame,
    emission_factor: float
) -> dict:

    grid_energy = calculate_grid_import(data)

    emissions = calculate_carbon_emissions(
        data,
        emission_factor
    )

    return {
        "grid_import_kwh": grid_energy,
        "emission_factor_kg_co2e_per_kwh": emission_factor,
        "carbon_emissions_kg_co2e": emissions,
        "carbon_emissions_tonnes_co2e": emissions / 1000
    }
