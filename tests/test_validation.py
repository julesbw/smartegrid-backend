
import numpy as np
import pandas as pd
import pytest

from app.services.validation import (
    validate_required_columns,
    validate_non_empty,
    filter_valid_readings,
    validate_numeric_columns,
    validate_timestamps,
    remove_duplicate_readings,
    prepare_readings
)


@pytest.fixture
def sample_data():

    return pd.DataFrame({
        "meter_id": ["M001", "M002", "M003"],
        "timestamp": [
            "2026-01-01T10:00:00Z",
            "2026-01-01T10:15:00Z",
            "2026-01-01T10:30:00Z"
        ],
        "energy_kwh": [10.0, 20.0, 100.0],
        "is_valid": [True, True, False]
    })


def test_required_columns(sample_data):

    validate_required_columns(
        sample_data,
        ["meter_id", "energy_kwh"]
    )


def test_missing_column(sample_data):

    with pytest.raises(ValueError):

        validate_required_columns(
            sample_data,
            ["unknown_column"]
        )


def test_empty_dataset():

    with pytest.raises(ValueError):

        validate_non_empty(pd.DataFrame())


def test_valid_readings(sample_data):

    result = filter_valid_readings(sample_data)

    assert len(result) == 2

    assert result["energy_kwh"].sum() == 30


def test_missing_validation_column(sample_data):

    data = sample_data.drop(columns="is_valid")

    with pytest.raises(ValueError):

        filter_valid_readings(data)


def test_simulation_mode(sample_data):

    data = sample_data.drop(columns="is_valid")

    result = filter_valid_readings(
        data,
        require_validation=False
    )

    assert len(result) == 3


def test_invalid_validation_type(sample_data):

    sample_data["is_valid"] = [
        "True", "False", "True"
    ]

    with pytest.raises(ValueError):

        filter_valid_readings(sample_data)


def test_negative_values(sample_data):

    sample_data.loc[0, "energy_kwh"] = -10

    with pytest.raises(ValueError):

        validate_numeric_columns(
            sample_data,
            ["energy_kwh"]
        )


def test_missing_numeric_values(sample_data):

    sample_data.loc[0, "energy_kwh"] = np.nan

    with pytest.raises(ValueError):

        validate_numeric_columns(
            sample_data,
            ["energy_kwh"]
        )


def test_infinite_values(sample_data):

    sample_data.loc[0, "energy_kwh"] = np.inf

    with pytest.raises(ValueError):

        validate_numeric_columns(
            sample_data,
            ["energy_kwh"]
        )


def test_non_numeric_column(sample_data):

    sample_data["energy_kwh"] = [
        "10", "20", "invalid"
    ]

    with pytest.raises(ValueError):

        validate_numeric_columns(
            sample_data,
            ["energy_kwh"]
        )


def test_invalid_timestamp(sample_data):

    sample_data.loc[0, "timestamp"] = "invalid-date"

    with pytest.raises(ValueError):

        validate_timestamps(sample_data)


def test_duplicate_readings(sample_data):

    data = pd.concat(
        [sample_data, sample_data],
        ignore_index=True
    )

    result = remove_duplicate_readings(data)

    assert len(result) == 3


def test_conflicting_duplicates(sample_data):

    duplicate = sample_data.iloc[[0]].copy()

    duplicate["energy_kwh"] = 99.0

    data = pd.concat(
        [sample_data, duplicate],
        ignore_index=True
    )

    with pytest.raises(ValueError):

        remove_duplicate_readings(data)


def test_prepare_readings(sample_data):

    result = prepare_readings(
        data=sample_data,
        required_columns=[
            "meter_id",
            "timestamp",
            "energy_kwh"
        ],
        numeric_columns=["energy_kwh"]
    )

    assert len(result) == 2

    assert result["energy_kwh"].sum() == 30


def test_all_readings_invalid(sample_data):

    sample_data["is_valid"] = False

    with pytest.raises(ValueError):

        prepare_readings(
            data=sample_data,
            required_columns=[
                "meter_id",
                "timestamp",
                "energy_kwh"
            ],
            numeric_columns=["energy_kwh"]
        )

