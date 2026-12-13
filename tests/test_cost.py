
import pandas as pd
import pytest

from app.services.cost import calculate_cost_summary


@pytest.fixture
def sample_data():
    return pd.DataFrame({
        "timestamp": [
            "2026-01-01T05:00:00Z",
            "2026-01-01T06:00:00Z",
            "2026-01-01T13:00:00Z",
            "2026-01-01T21:00:00Z",
            "2026-01-03T11:00:00Z",
            "2026-01-01T15:00:00Z"
        ],
        "energy_kwh": [8, 15, 30, 18, 12, 150],
        "grid_import_kwh": [5, 10, 20, 15, 10, 100],
        "grid_export_kwh": [0, 2, 3, 0, 5, 50],
        "tariff_band": [
            "off_peak",
            "peak",
            "peak",
            "off_peak",
            "weekend",
            "peak"
        ],
        "tariff_rate_eur_per_kwh": [
            0.18, 0.25, 0.25, 0.18, 0.20, 0.25
        ],
        "is_valid": [
            True, True, True, True, True, False
        ]
    })


def test_peak_energy(sample_data):
    result = calculate_cost_summary(sample_data)
    assert result["peak_energy_kwh"] == 30


def test_off_peak_energy(sample_data):
    result = calculate_cost_summary(sample_data)
    assert result["off_peak_energy_kwh"] == 20


def test_weekend_energy(sample_data):
    result = calculate_cost_summary(sample_data)
    assert result["weekend_energy_kwh"] == 10


def test_peak_cost(sample_data):
    result = calculate_cost_summary(sample_data)
    assert result["peak_cost_eur"] == pytest.approx(7.50)


def test_off_peak_cost(sample_data):
    result = calculate_cost_summary(sample_data)
    assert result["off_peak_cost_eur"] == pytest.approx(3.60)


def test_weekend_cost(sample_data):
    result = calculate_cost_summary(sample_data)
    assert result["weekend_cost_eur"] == pytest.approx(2.00)


def test_total_cost(sample_data):
    result = calculate_cost_summary(sample_data)
    assert result["total_cost_eur"] == pytest.approx(13.10)


def test_theoretical_cost(sample_data):
    result = calculate_cost_summary(sample_data)
    assert result["theoretical_cost_eur"] == pytest.approx(18.33)


def test_energy_savings(sample_data):
    result = calculate_cost_summary(sample_data)
    assert result["energy_savings_eur"] == pytest.approx(5.23)


def test_savings_percentage(sample_data):
    result = calculate_cost_summary(sample_data)

    assert result["savings_percentage"] == pytest.approx(
        5.23 / 18.33 * 100
    )


def test_export_revenue(sample_data):
    result = calculate_cost_summary(
        sample_data,
        export_rate=0.08
    )

    assert result["export_revenue_eur"] == pytest.approx(0.80)


def test_net_cost(sample_data):
    result = calculate_cost_summary(
        sample_data,
        export_rate=0.08
    )

    assert result["net_cost_eur"] == pytest.approx(12.30)


def test_dynamic_tariffs(sample_data):
    result = calculate_cost_summary(
        sample_data,
        peak_rate=0.40,
        off_peak_rate=0.20,
        weekend_rate=0.30,
        use_dataset_tariffs=False
    )

    assert result["total_cost_eur"] == pytest.approx(19.00)


def test_invalid_readings(sample_data):
    result = calculate_cost_summary(sample_data)

    total_import = (
        result["peak_energy_kwh"] +
        result["off_peak_energy_kwh"] +
        result["weekend_energy_kwh"]
    )

    assert total_import == 60


def test_negative_tariff(sample_data):
    with pytest.raises(ValueError):
        calculate_cost_summary(
            sample_data,
            peak_rate=-0.25,
            use_dataset_tariffs=False
        )


def test_invalid_schedule(sample_data):
    with pytest.raises(ValueError):
        calculate_cost_summary(
            sample_data,
            peak_start=22,
            peak_end=7,
            use_dataset_tariffs=False
        )


def test_custom_peak_hours(sample_data):
    result = calculate_cost_summary(
        sample_data,
        peak_start=10,
        peak_end=18,
        use_dataset_tariffs=False
    )

    assert result["peak_energy_kwh"] == 20
    assert result["off_peak_energy_kwh"] == 30
    assert result["weekend_energy_kwh"] == 10
