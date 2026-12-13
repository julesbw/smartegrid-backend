
import pandas as pd
import pytest

from app.services.energy import (
    calculate_total_energy,
    calculate_solar_generation,
    calculate_grid_import,
    calculate_grid_export,
    calculate_battery_charge,
    calculate_battery_discharge,
    calculate_net_grid_energy,
    calculate_energy_summary
)


@pytest.fixture
def sample_data():
    return pd.DataFrame({
        "energy_kwh": [10, 20, 100],
        "solar_generation_kwh": [4, 8, 50],
        "grid_import_kwh": [7, 12, 80],
        "grid_export_kwh": [0, 1, 30],
        "battery_charge_kwh": [1, 0, 10],
        "battery_discharge_kwh": [0, 1, 10],
        "is_valid": [True, True, False]
    })


def test_total_energy(sample_data):
    assert calculate_total_energy(sample_data) == 30


def test_solar_generation(sample_data):
    assert calculate_solar_generation(sample_data) == 12


def test_grid_import(sample_data):
    assert calculate_grid_import(sample_data) == 19


def test_grid_export(sample_data):
    assert calculate_grid_export(sample_data) == 1


def test_battery_charge(sample_data):
    assert calculate_battery_charge(sample_data) == 1


def test_battery_discharge(sample_data):
    assert calculate_battery_discharge(sample_data) == 1


def test_net_grid_energy(sample_data):
    assert calculate_net_grid_energy(sample_data) == 18


def test_energy_summary(sample_data):
    expected = {
        "total_energy_kwh": 30,
        "solar_generation_kwh": 12,
        "grid_import_kwh": 19,
        "grid_export_kwh": 1,
        "battery_charge_kwh": 1,
        "battery_discharge_kwh": 1,
        "net_grid_energy_kwh": 18
    }

    assert calculate_energy_summary(sample_data) == expected
