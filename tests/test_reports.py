
from pathlib import Path

import pandas as pd
import pytest

from app.services.reports import (
    filter_report_data,
    generate_report_summary,
    generate_csv_report,
    generate_pdf_report,
    generate_comparison_summary
)


@pytest.fixture
def sample_data():

    return pd.DataFrame({
        "timestamp": [
            "2026-01-01T10:00:00Z",
            "2026-01-01T10:15:00Z",
            "2026-01-02T10:00:00Z",
            "2026-01-02T10:15:00Z",
            "2026-01-02T10:30:00Z"
        ],
        "meter_id": [
            "M001", "M002", "M001", "M002", "M001"
        ],
        "energy_kwh": [10, 20, 15, 25, 100],
        "solar_generation_kwh": [2, 4, 3, 5, 0],
        "grid_import_kwh": [8, 16, 12, 20, 100],
        "grid_export_kwh": [0, 0, 0, 0, 0],
        "battery_charge_kwh": [0, 0, 0, 0, 0],
        "battery_discharge_kwh": [0, 0, 0, 0, 0],
        "power_w": [40000, 80000, 60000, 100000, 400000],
        "tariff_band": ["peak"] * 5,
        "tariff_rate_eur_per_kwh": [0.25] * 5,
        "grid_emissions_kg_co2e": [
            0.592, 1.184, 0.888, 1.480, 7.4
        ],
        "is_valid": [
            True, True, True, True, False
        ]
    })


# 1. Data filtering tests

def test_filter_by_date(sample_data):

    result = filter_report_data(
        sample_data,
        "2026-01-01",
        "2026-01-01"
    )

    assert len(result) == 2


def test_filter_by_meter(sample_data):

    result = filter_report_data(
        sample_data,
        "2026-01-01",
        "2026-01-02",
        meter_id="M001"
    )

    assert len(result) == 2
    assert (result["meter_id"] == "M001").all()


def test_exclude_invalid_readings(sample_data):

    result = filter_report_data(
        sample_data,
        "2026-01-01",
        "2026-01-02"
    )

    assert len(result) == 4
    assert result["is_valid"].all()


def test_invalid_date_range(sample_data):

    with pytest.raises(ValueError):

        filter_report_data(
            sample_data,
            "2026-01-02",
            "2026-01-01"
        )


def test_invalid_date(sample_data):

    with pytest.raises(ValueError):

        filter_report_data(
            sample_data,
            "invalid-date",
            "2026-01-02"
        )


def test_unknown_meter(sample_data):

    with pytest.raises(ValueError):

        filter_report_data(
            sample_data,
            "2026-01-01",
            "2026-01-02",
            meter_id="M999"
        )


def test_empty_period(sample_data):

    with pytest.raises(ValueError):

        filter_report_data(
            sample_data,
            "2026-02-01",
            "2026-02-02"
        )


# 2. Report summary tests

def test_report_metadata(sample_data):

    result = generate_report_summary(
        sample_data,
        "2026-01-01",
        "2026-01-02"
    )

    assert result["metadata"]["total_readings"] == 4
    assert result["metadata"]["total_meters"] == 2


def test_report_energy(sample_data):

    result = generate_report_summary(
        sample_data,
        "2026-01-01",
        "2026-01-02"
    )

    assert result["energy"]["total_energy_kwh"] == 70
    assert result["energy"]["grid_import_kwh"] == 56


def test_report_cost(sample_data):

    result = generate_report_summary(
        sample_data,
        "2026-01-01",
        "2026-01-02"
    )

    assert result["cost"]["total_cost_eur"] == (
        pytest.approx(14.0)
    )

    assert result["cost"]["theoretical_cost_eur"] == (
        pytest.approx(17.5)
    )

    assert result["cost"]["energy_savings_eur"] == (
        pytest.approx(3.5)
    )


def test_report_carbon(sample_data):

    result = generate_report_summary(
        sample_data,
        "2026-01-01",
        "2026-01-02",
        emission_factor=0.074
    )

    assert result["carbon"][
        "carbon_emissions_kg_co2e"
    ] == pytest.approx(4.144)


# 3. CSV report tests

def test_generate_csv(sample_data, tmp_path):

    output = tmp_path / "report.csv"

    result = generate_csv_report(
        sample_data,
        "2026-01-01",
        "2026-01-02",
        str(output)
    )

    assert Path(result).exists()
    assert output.stat().st_size > 0


def test_csv_content(sample_data, tmp_path):

    output = tmp_path / "report.csv"

    generate_csv_report(
        sample_data,
        "2026-01-01",
        "2026-01-02",
        str(output)
    )

    result = pd.read_csv(output)

    assert len(result) == 4
    assert "grid_cost_eur" in result.columns
    assert "energy_savings_eur" in result.columns

    assert result["grid_cost_eur"].sum() == (
        pytest.approx(14.0)
    )


def test_invalid_csv_extension(sample_data, tmp_path):

    with pytest.raises(ValueError):

        generate_csv_report(
            sample_data,
            "2026-01-01",
            "2026-01-02",
            str(tmp_path / "report.txt")
        )


# 4. PDF report tests

def test_generate_pdf(sample_data, tmp_path):

    output = tmp_path / "report.pdf"

    result = generate_pdf_report(
        sample_data,
        "2026-01-01",
        "2026-01-02",
        str(output)
    )

    assert Path(result).exists()
    assert output.stat().st_size > 0

    assert output.read_bytes().startswith(b"%PDF-")


def test_pdf_with_alerts(sample_data, tmp_path):

    output = tmp_path / "alerts_report.pdf"

    generate_pdf_report(
        sample_data,
        "2026-01-01",
        "2026-01-02",
        str(output),
        thresholds={"power_w": 50000}
    )

    assert output.exists()
    assert output.read_bytes().startswith(b"%PDF-")


def test_pdf_with_comparison(sample_data, tmp_path):

    output = tmp_path / "comparison.pdf"

    generate_pdf_report(
        sample_data,
        "2026-01-02",
        "2026-01-02",
        str(output),
        include_comparison=True
    )

    assert output.exists()
    assert output.read_bytes().startswith(b"%PDF-")


def test_invalid_pdf_extension(sample_data, tmp_path):

    with pytest.raises(ValueError):

        generate_pdf_report(
            sample_data,
            "2026-01-01",
            "2026-01-02",
            str(tmp_path / "report.txt")
        )


# 5. Period comparison tests

def test_automatic_comparison(sample_data):

    result = generate_comparison_summary(
        sample_data,
        "2026-01-02",
        "2026-01-02"
    )

    assert result["previous_period"][
        "start_date"
    ] == "2026-01-01"

    assert result["metrics"]["energy_consumption"][
        "percentage_variance"
    ] == pytest.approx(33.333333)


def test_custom_comparison(sample_data):

    result = generate_comparison_summary(
        sample_data,
        "2026-01-02",
        "2026-01-02",
        previous_start_date="2026-01-01",
        previous_end_date="2026-01-01"
    )

    assert result["metrics"]["electricity_cost"][
        "percentage_variance"
    ] == pytest.approx(33.333333)


def test_overlapping_periods(sample_data):

    with pytest.raises(ValueError):

        generate_comparison_summary(
            sample_data,
            "2026-01-02",
            "2026-01-02",
            previous_start_date="2026-01-02",
            previous_end_date="2026-01-02"
        )


def test_different_period_duration(sample_data):

    with pytest.raises(ValueError):

        generate_comparison_summary(
            sample_data,
            "2026-01-02",
            "2026-01-02",
            previous_start_date="2025-12-30",
            previous_end_date="2026-01-01"
        )


def test_incomplete_custom_dates(sample_data):

    with pytest.raises(ValueError):

        generate_comparison_summary(
            sample_data,
            "2026-01-02",
            "2026-01-02",
            previous_start_date="2026-01-01"
        )


def test_missing_previous_period(sample_data):

    with pytest.raises(ValueError):

        generate_comparison_summary(
            sample_data,
            "2026-01-01",
            "2026-01-01"
        )
