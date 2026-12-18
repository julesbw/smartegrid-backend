"""Explicit tariff and carbon context providers.

No provider in this module infers a timezone for naive historical
measurements.  A caller must choose a provider whose source context is known.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Mapping, Protocol

import pandas as pd

from app.analytics.business.validation import (
    finite_number,
    require_naive_datetime,
    validate_required_columns,
    validate_timestamps,
)


class MissingContextError(ValueError):
    """Raised when required tariff or carbon context is unavailable."""


@dataclass(frozen=True)
class TariffQuote:
    band: str
    import_rate_eur_per_kwh: float
    export_rate_eur_per_kwh: float | None = None

    def __post_init__(self) -> None:
        if self.band not in {"peak", "off_peak", "weekend"}:
            raise ValueError(f"Unsupported tariff band: {self.band}")
        if (
            not finite_number(self.import_rate_eur_per_kwh)
            or self.import_rate_eur_per_kwh < 0
        ):
            raise ValueError("Invalid import tariff rate")
        if self.export_rate_eur_per_kwh is not None:
            if (
                not finite_number(self.export_rate_eur_per_kwh)
                or self.export_rate_eur_per_kwh < 0
            ):
                raise ValueError("Invalid export tariff rate")


class TariffProvider(Protocol):
    """Return explicit tariff context for one source observation."""

    def quote(self, meter_id: str, timestamp: datetime) -> TariffQuote | None:
        ...


class StaticTariffProvider:
    """Explicitly configured quote used for controlled integrations/tests."""

    def __init__(self, quote: TariffQuote):
        self.quote_value = quote

    def quote(self, meter_id: str, timestamp: datetime) -> TariffQuote:
        require_naive_datetime(timestamp)
        return self.quote_value


class MappingTariffProvider:
    """Tariff provider keyed by the exact meter/timestamp observation."""

    def __init__(
        self,
        quotes: Mapping[tuple[str, datetime], TariffQuote],
    ):
        self.quotes = dict(quotes)

    def quote(self, meter_id: str, timestamp: datetime) -> TariffQuote | None:
        require_naive_datetime(timestamp)
        return self.quotes.get((meter_id, timestamp))


class DataFrameTariffProvider:
    """Use explicitly recorded tariff columns from Daniela's reference data."""

    def __init__(self, data: pd.DataFrame):
        validate_required_columns(
            data,
            ["meter_id", "timestamp", "tariff_band", "tariff_rate_eur_per_kwh"],
        )
        normalized = validate_timestamps(data)
        if normalized.duplicated(subset=["meter_id", "timestamp"]).any():
            raise ValueError("Duplicate tariff context observations")

        self._quotes: dict[tuple[str, datetime], TariffQuote] = {}
        has_export_rate = "export_rate_eur_per_kwh" in normalized.columns
        for row in normalized.itertuples(index=False):
            values = row._asdict()
            export_rate = (
                values.get("export_rate_eur_per_kwh")
                if has_export_rate
                else None
            )
            self._quotes[(str(values["meter_id"]), values["timestamp"])] = TariffQuote(
                band=str(values["tariff_band"]),
                import_rate_eur_per_kwh=float(
                    values["tariff_rate_eur_per_kwh"]
                ),
                export_rate_eur_per_kwh=(
                    None if pd.isna(export_rate) else float(export_rate)
                ),
            )

    def quote(self, meter_id: str, timestamp: datetime) -> TariffQuote | None:
        require_naive_datetime(timestamp)
        return self._quotes.get((meter_id, timestamp))


@dataclass(frozen=True)
class CarbonQuote:
    """Explicit carbon context for one source observation."""

    factor_kg_co2e_per_kwh: float | None = None
    emissions_kg_co2e: float | None = None
    method: str = "explicit"

    def __post_init__(self) -> None:
        if self.factor_kg_co2e_per_kwh is None and self.emissions_kg_co2e is None:
            raise ValueError("A carbon factor or explicit emissions is required")
        for value, name in (
            (self.factor_kg_co2e_per_kwh, "carbon factor"),
            (self.emissions_kg_co2e, "carbon emissions"),
        ):
            if value is not None and (
                not finite_number(value) or value < 0
            ):
                raise ValueError(f"Invalid {name}")
        if not self.method:
            raise ValueError("Carbon method must not be empty")


class CarbonProvider(Protocol):
    """Return explicit carbon context for one source observation."""

    def quote(self, meter_id: str, timestamp: datetime) -> CarbonQuote | None:
        ...


class StaticCarbonProvider:
    def __init__(self, factor_kg_co2e_per_kwh: float):
        self.quote_value = CarbonQuote(
            factor_kg_co2e_per_kwh=factor_kg_co2e_per_kwh,
            method="static",
        )

    def quote(self, meter_id: str, timestamp: datetime) -> CarbonQuote:
        require_naive_datetime(timestamp)
        return self.quote_value


class MappingCarbonProvider:
    def __init__(self, quotes: Mapping[tuple[str, datetime], CarbonQuote]):
        self.quotes = dict(quotes)

    def quote(self, meter_id: str, timestamp: datetime) -> CarbonQuote | None:
        require_naive_datetime(timestamp)
        return self.quotes.get((meter_id, timestamp))


class DataFrameCarbonProvider:
    """Use the reference emissions column without inventing a factor."""

    def __init__(self, data: pd.DataFrame):
        validate_required_columns(
            data,
            ["meter_id", "timestamp", "grid_emissions_kg_co2e"],
        )
        normalized = validate_timestamps(data)
        if normalized.duplicated(subset=["meter_id", "timestamp"]).any():
            raise ValueError("Duplicate carbon context observations")

        self._quotes: dict[tuple[str, datetime], CarbonQuote] = {}
        for row in normalized.itertuples(index=False):
            values = row._asdict()
            self._quotes[(str(values["meter_id"]), values["timestamp"])] = CarbonQuote(
                emissions_kg_co2e=float(values["grid_emissions_kg_co2e"]),
                method="reference",
            )

    def quote(self, meter_id: str, timestamp: datetime) -> CarbonQuote | None:
        require_naive_datetime(timestamp)
        return self._quotes.get((meter_id, timestamp))
