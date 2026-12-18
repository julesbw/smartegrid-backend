"""Explicit-context electricity cost calculations."""

from __future__ import annotations

from math import fsum
from typing import Iterable

import pandas as pd

from app.analytics.business.providers import (
    MissingContextError,
    TariffProvider,
)
from app.analytics.business.validation import prepare_dataframe
from app.contracts.analytics import CostAnalysis
from app.schemas.telemetry import TelemetryReading


_REQUIRED_COLUMNS = (
    "meter_id",
    "timestamp",
    "energy_kwh",
    "grid_import_kwh",
    "grid_export_kwh",
)


def _quotes(
    data: pd.DataFrame,
    provider: TariffProvider,
) -> list:
    quotes = []
    for row in data.itertuples(index=False):
        values = row._asdict()
        quote = provider.quote(
            str(values["meter_id"]),
            values["timestamp"],
        )
        if quote is None:
            raise MissingContextError(
                f"Missing tariff context for {values['meter_id']} "
                f"{values['timestamp']}"
            )
        quotes.append(quote)
    return quotes


def calculate_cost_analysis(
    data: pd.DataFrame,
    tariff_provider: TariffProvider | None,
) -> CostAnalysis | None:
    """Calculate costs or return ``None`` when tariff context is absent."""

    frame = prepare_dataframe(
        data,
        required_columns=_REQUIRED_COLUMNS,
        numeric_columns=("energy_kwh", "grid_import_kwh", "grid_export_kwh"),
    )
    if frame.empty or tariff_provider is None:
        return None

    quotes = _quotes(frame, tariff_provider)
    import_costs = [
        float(row.grid_import_kwh) * quote.import_rate_eur_per_kwh
        for row, quote in zip(frame.itertuples(index=False), quotes)
    ]
    theoretical_costs = [
        float(row.energy_kwh) * quote.import_rate_eur_per_kwh
        for row, quote in zip(frame.itertuples(index=False), quotes)
    ]

    export_values = [float(row.grid_export_kwh) for row in frame.itertuples(index=False)]
    if any(value > 0 and quote.export_rate_eur_per_kwh is None
           for value, quote in zip(export_values, quotes)):
        raise MissingContextError("Missing export tariff context")

    export_revenue = fsum(
        value * (quote.export_rate_eur_per_kwh or 0.0)
        for value, quote in zip(export_values, quotes)
    )

    band_energy = {
        band: fsum(
            float(row.grid_import_kwh)
            for row, quote in zip(frame.itertuples(index=False), quotes)
            if quote.band == band
        )
        for band in ("peak", "off_peak", "weekend")
    }
    band_cost = {
        band: fsum(
            cost
            for cost, quote in zip(import_costs, quotes)
            if quote.band == band
        )
        for band in ("peak", "off_peak", "weekend")
    }

    total_cost = fsum(import_costs)
    theoretical_cost = fsum(theoretical_costs)
    savings = theoretical_cost - total_cost

    return CostAnalysis(
        peak_energy_kwh=band_energy["peak"],
        off_peak_energy_kwh=band_energy["off_peak"],
        weekend_energy_kwh=band_energy["weekend"],
        peak_cost_eur=band_cost["peak"],
        off_peak_cost_eur=band_cost["off_peak"],
        weekend_cost_eur=band_cost["weekend"],
        total_cost_eur=total_cost,
        theoretical_cost_eur=theoretical_cost,
        energy_savings_eur=savings,
        savings_percentage=(savings / theoretical_cost * 100
                            if theoretical_cost > 0 else 0.0),
        export_revenue_eur=export_revenue,
        net_cost_eur=total_cost - export_revenue,
    )


def calculate_cost_summary(
    data: pd.DataFrame,
    tariff_provider: TariffProvider | None,
) -> dict[str, float] | None:
    result = calculate_cost_analysis(data, tariff_provider)
    if result is None:
        return None
    return result.__dict__.copy()
