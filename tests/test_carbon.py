
import pandas as pd
import pytest

from app.services.carbon import (
    calculate_carbon_emissions,
    calculate_dynamic_carbon_emissions,
    calculate_reference_emissions,
    calculate_weighted_emission_factor,
    calculate_carbon_summary
)


@pytest.fixture
def sample_data():
    return pd.DataFrame({
        "grid_import_kwh": [10, 20, 100],
        "grid_emissions_kg_co2e": [0.5, 1.8, 8.0],
        "emission_factor": [0.05, 0.09, 0.08],
        "is_valid": [True, True, False]
    })


def test_constant_emissions(sample_data):
    result = calculate_carbon_emissions(sample_data, 0.08)

    assert result == pytest.approx(2.4)


def test_dynamic_emissions(sample_data):
    result = calculate_dynamic_carbon_emissions(sample_data)

    assert result == pytest.approx(2.3)


def test_reference_emissions(sample_data):
    result = calculate_reference_emissions(sample_data)

    assert result == pytest.approx(2.3)


def test_weighted_emission_factor(sample_data):
    result = calculate_weighted_emission_factor(sample_data)

    assert result == pytest.approx(2.3 / 30)


def test_zero_emission_factor(sample_data):
    result = calculate_carbon_emissions(sample_data, 0)

    assert result == 0


def test_negative_emission_factor(sample_data):
    with pytest.raises(ValueError):
        calculate_carbon_emissions(sample_data, -0.08)


def test_zero_grid_import():
    data = pd.DataFrame({
        "grid_import_kwh": [0, 0],
        "is_valid": [True, True]
    })

    assert calculate_carbon_emissions(data, 0.08) == 0


def test_carbon_summary(sample_data):
    result = calculate_carbon_summary(sample_data, 0.08)

    assert result["grid_import_kwh"] == 30

    assert result["carbon_emissions_kg_co2e"] == (
        pytest.approx(2.4)
    )

    assert result["carbon_emissions_tonnes_co2e"] == (
        pytest.approx(0.0024)
    )
