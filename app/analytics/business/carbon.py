"""Explicit-context carbon calculations."""

from __future__ import annotations

from math import fsum

import pandas as pd

from app.analytics.business.providers import CarbonProvider, MissingContextError
from app.analytics.business.validation import prepare_dataframe
from app.contracts.analytics import CarbonAnalysis


def calculate_carbon_analysis(
    data: pd.DataFrame,
    carbon_provider: CarbonProvider | None,
) -> CarbonAnalysis | None:
    frame = prepare_dataframe(
        data,
        required_columns=["meter_id", "timestamp", "grid_import_kwh"],
        numeric_columns=["grid_import_kwh"],
    )
    if frame.empty or carbon_provider is None:
        return None

    quotes = []
    for row in frame.itertuples(index=False):
        values = row._asdict()
        quote = carbon_provider.quote(
            str(values["meter_id"]),
            values["timestamp"],
        )
        if quote is None:
            raise MissingContextError(
                f"Missing carbon context for {values['meter_id']} "
                f"{values['timestamp']}"
            )
        quotes.append(quote)

    emissions = fsum(
        (
            quote.emissions_kg_co2e
            if quote.emissions_kg_co2e is not None
            else float(row.grid_import_kwh)
            * float(quote.factor_kg_co2e_per_kwh)
        )
        for row, quote in zip(frame.itertuples(index=False), quotes)
    )
    grid_import = fsum(float(value) for value in frame["grid_import_kwh"])
    weighted_factor = emissions / grid_import if grid_import > 0 else None
    methods = sorted({quote.method for quote in quotes})

    return CarbonAnalysis(
        grid_import_kwh=grid_import,
        emission_factor_kg_co2e_per_kwh=weighted_factor,
        carbon_emissions_kg_co2e=emissions,
        carbon_emissions_tonnes_co2e=emissions / 1000,
        method=methods[0] if len(methods) == 1 else "mixed:" + ",".join(methods),
    )
