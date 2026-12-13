
import pandas as pd
import pytest

from app.services.variance import (
    calculate_absolute_variance,
    calculate_percentage_variance,
    calculate_variance_summary,
    compare_periods
)


def test_absolute_increase():
    assert calculate_absolute_variance(120, 100) == 20


def test_absolute_decrease():
    assert calculate_absolute_variance(80, 100) == -20


def test_percentage_increase():
    assert calculate_percentage_variance(
        120, 100
    ) == pytest.approx(20)


def test_percentage_decrease():
    assert calculate_percentage_variance(
        80, 100
    ) == pytest.approx(-20)


def test_no_variation():
    assert calculate_percentage_variance(100, 100) == 0


def test_zero_current_value():
    assert calculate_percentage_variance(0, 100) == -100


def test_zero_previous_value():
    assert calculate_percentage_variance(50, 0) is None


def test_both_values_zero():
    assert calculate_percentage_variance(0, 0) is None


def test_negative_previous_value():
    assert calculate_percentage_variance(10, -5) is None


def test_invalid_values():
    with pytest.raises(ValueError):
        calculate_percentage_variance(float("nan"), 100)


def test_increasing_trend():
    result = calculate_variance_summary(120, 100)

    assert result["trend"] == "increase"


def test_decreasing_trend():
    result = calculate_variance_summary(80, 100)

    assert result["trend"] == "decrease"


def test_stable_trend():
    result = calculate_variance_summary(100, 100)

    assert result["trend"] == "stable"


def test_variance_summary():
    result = calculate_variance_summary(80, 100)

    expected = {
        "previous_value": 100,
        "current_value": 80,
        "absolute_variance": -20,
        "percentage_variance": -20,
        "trend": "decrease"
    }

    assert result == expected


def test_compare_periods():
    previous_data = pd.DataFrame({
        "energy_kwh": [100],
        "grid_import_kwh": [80],
        "grid_export_kwh": [0],
        "tariff_band": ["peak"],
        "tariff_rate_eur_per_kwh": [0.25],
        "is_valid": [True]
    })

    current_data = pd.DataFrame({
        "energy_kwh": [120],
        "grid_import_kwh": [100],
        "grid_export_kwh": [0],
        "tariff_band": ["peak"],
        "tariff_rate_eur_per_kwh": [0.25],
        "is_valid": [True]
    })

    result = compare_periods(
        current_data,
        previous_data
    )

    assert result["energy_consumption"][
        "percentage_variance"
    ] == pytest.approx(20)

    assert result["grid_import"][
        "percentage_variance"
    ] == pytest.approx(25)

    assert result["electricity_cost"][
        "percentage_variance"
    ] == pytest.approx(25)

    assert result["carbon_emissions"][
        "percentage_variance"
    ] == pytest.approx(25)
