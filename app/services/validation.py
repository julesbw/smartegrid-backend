
import math
from numbers import Real

import numpy as np
import pandas as pd


def finite_number(value) -> bool:
    return isinstance(value, Real) and not isinstance(value, bool) and math.isfinite(value)


def validate_required_columns(
    data: pd.DataFrame,
    required_columns: list[str]
) -> None:

    if not isinstance(data, pd.DataFrame) or not data.columns.is_unique:
        raise ValueError("Expected a DataFrame with unique columns")
    missing = [
        column
        for column in required_columns
        if column not in data.columns
    ]

    if missing:
        raise ValueError(f"Missing columns: {missing}")


def validate_non_empty(
    data: pd.DataFrame
) -> None:

    if data.empty:
        raise ValueError("No readings available")


def filter_valid_readings(
    data: pd.DataFrame,
    require_validation: bool = True
) -> pd.DataFrame:

    validate_required_columns(data, [])
    if "is_valid" not in data.columns:

        if require_validation:
            raise ValueError(
                "Missing is_valid column"
            )

        return data.copy()

    if not pd.api.types.is_bool_dtype(data["is_valid"]):
        raise ValueError(
            "is_valid must contain boolean values"
        )

    return data.loc[
        data["is_valid"].fillna(False)
    ].copy()


def validate_numeric_columns(
    data: pd.DataFrame,
    columns: list[str],
    allow_negative: bool = False
) -> None:

    validate_required_columns(data, columns)

    for column in columns:

        values = data[column]

        if not pd.api.types.is_numeric_dtype(values):
            raise ValueError(
                f"Non-numeric column: {column}"
            )

        if pd.api.types.is_bool_dtype(values):
            raise ValueError(
                f"Boolean values in numeric column: {column}"
            )

        if values.isna().any():
            raise ValueError(
                f"Missing values in {column}"
            )

        if not np.isfinite(values).all():
            raise ValueError(
                f"Non-finite values in {column}"
            )

        if not allow_negative and (values < 0).any():
            raise ValueError(
                f"Negative values in {column}"
            )


def validate_timestamps(
    data: pd.DataFrame
) -> pd.DataFrame:

    validate_required_columns(
        data,
        ["timestamp"]
    )

    result = data.copy()

    result["timestamp"] = pd.to_datetime(
        result["timestamp"],
        utc=True,
        errors="coerce", format="ISO8601"
    )

    if result["timestamp"].isna().any():
        raise ValueError("Invalid timestamps")

    return result


def remove_duplicate_readings(
    data: pd.DataFrame
) -> pd.DataFrame:

    keys = ["meter_id", "timestamp"]

    validate_required_columns(data, keys)

    if data[keys].isna().any().any():
        raise ValueError("Missing reading identifiers")

    if not data["meter_id"].map(lambda v: isinstance(v, str) and bool(v.strip())).all():
        raise ValueError("Invalid meter identifier")
    result = data.drop_duplicates().copy()

    # Reject conflicting readings with the same identity
    if result.duplicated(subset=keys).any():
        raise ValueError(
            "Conflicting duplicate readings"
        )

    return result


def prepare_readings(
    data: pd.DataFrame,
    required_columns: list[str],
    numeric_columns: list[str],
    require_validation: bool = True
) -> pd.DataFrame:

    validate_required_columns(
        data,
        required_columns
    )

    result = filter_valid_readings(
        data,
        require_validation
    )

    validate_non_empty(result)

    result = validate_timestamps(result)

    result = remove_duplicate_readings(result)

    validate_numeric_columns(
        result,
        numeric_columns
    )

    return result
