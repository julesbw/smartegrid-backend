
import pandas as pd
import pytest

from app.services.cost import calculate_cost_summary


@pytest.fixture
def sample_data():
    return pd.DataFrame({
        "timestamp": [
            "2026-01-01T06:00:00Z",
            "2026-01-01T07:00:00Z",
            "2026-01-01T13:00:00Z",
            "2026-01-01T21:00:00Z",
            "2026-01-01T15:00:00Z"
        ],
        "grid_import_kwh": [5, 10, 20, 15, 100],
        "grid_export_kwh": [0, 2, 3, 0, 50],
        "is_valid": [True, True, True, True, False]
    })


def test_peak_energy(sample_data):
    result = calculate_cost_summary(sample_data)
    assert result["peak_energy_kwh"] == 30


def test_off_peak_energy(sample_data):
    result = calculate_cost_summary(sample_data)
    assert result["off_peak_energy_kwh"] == 20


def test_peak_cost(sample_data):
    result = calculate_cost_summary(sample_data)
    assert result["peak_cost_eur"] == pytest.approx(9.0)


def test_off_peak_cost(sample_data):
    result = calculate_cost_summary(sample_data)
    assert result["off_peak_cost_eur"] == pytest.approx(3.0)


def test_total_cost(sample_data):
    result = calculate_cost_summary(sample_data)
    assert result["total_cost_eur"] == pytest.approx(12.0)


def test_export_revenue(sample_data):
    result = calculate_cost_summary(sample_data)
    assert result["export_revenue_eur"] == pytest.approx(0.40)


def test_net_cost(sample_data):
    result = calculate_cost_summary(sample_data)
    assert result["net_cost_eur"] == pytest.approx(11.60)


def test_dynamic_tariffs(sample_data):
    result = calculate_cost_summary(
        sample_data,
        peak_rate=0.40,
        off_peak_rate=0.20,
        export_rate=0.10
    )

    assert result["total_cost_eur"] == pytest.approx(16.0)
    assert result["export_revenue_eur"] == pytest.approx(0.50)
    assert result["net_cost_eur"] == pytest.approx(15.50)


def test_invalid_readings(sample_data):
    result = calculate_cost_summary(sample_data)

    total_import = (
        result["peak_energy_kwh"] +
        result["off_peak_energy_kwh"]
    )

    assert total_import == 50


def test_custom_peak_hours(sample_data):
    result = calculate_cost_summary(
        sample_data,
        peak_start=10,
        peak_end=18
    )

    assert result["peak_energy_kwh"] == 20
    assert result["off_peak_energy_kwh"] == 30
