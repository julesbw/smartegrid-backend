"""Async adapter from Phase 1 telemetry contracts to Business Logic."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Mapping

from app.analytics.business.alerts import detect_threshold_alerts
from app.analytics.business.aggregation import aggregate_readings
from app.analytics.business.carbon import calculate_carbon_analysis
from app.analytics.business.cost import calculate_cost_analysis
from app.analytics.business.energy import calculate_energy_analysis
from app.analytics.business.providers import (
    CarbonProvider,
    MissingContextError,
    TariffProvider,
)
from app.analytics.business.types import AggregatedWindow
from app.analytics.business.validation import (
    telemetry_to_dataframe,
    validate_readings,
    validate_request_range,
)
from app.contracts.analytics import (
    AnalyticsRequest,
    BusinessLogicResult,
    EnergyAnalysis,
)


class BusinessLogicAdapter:
    """Run the synchronous Business Logic implementation off the event loop."""

    def __init__(
        self,
        tariff_provider: TariffProvider | None = None,
        carbon_provider: CarbonProvider | None = None,
        thresholds: Mapping[str, float] | None = None,
    ):
        self.tariff_provider = tariff_provider
        self.carbon_provider = carbon_provider
        self.thresholds = dict(thresholds or {})

    async def analyze(
        self,
        request: AnalyticsRequest,
    ) -> tuple[BusinessLogicResult, ...]:
        """Conform to ``BusinessLogicPort`` without pandas in MQTT callbacks."""

        return await asyncio.to_thread(self._analyze_sync, request)

    def aggregate(self, request: AnalyticsRequest) -> tuple[AggregatedWindow, ...]:
        """Expose internal aggregation for verification and future services."""

        validate_request_range(request.start, request.end)
        validate_readings(
            request.readings,
            meter_ids=request.meter_ids,
            start=request.start,
            end=request.end,
        )
        return aggregate_readings(
            request.readings,
            request.aggregation,
            request.start,
            request.end,
        )

    def _analyze_sync(
        self,
        request: AnalyticsRequest,
    ) -> tuple[BusinessLogicResult, ...]:
        windows = self.aggregate(request)
        source_by_key = {
            (reading.meter_id, reading.timestamp): reading
            for reading in request.readings
        }

        selected_keys_by_meter: dict[str, set[tuple[str, object]]] = defaultdict(set)
        for window in windows:
            selected_keys_by_meter[window.meter_id].update(window.source_keys)

        results: list[BusinessLogicResult] = []
        for meter_id in sorted(request.meter_ids):
            selected = [
                source_by_key[key]
                for key in sorted(
                    selected_keys_by_meter.get(meter_id, set()),
                    key=lambda item: item[1],
                )
            ]

            if selected:
                frame = telemetry_to_dataframe(selected)
                energy = calculate_energy_analysis(frame)
                cost = self._calculate_cost(frame)
                carbon = self._calculate_carbon(frame)
                alerts = (
                    detect_threshold_alerts(frame, self.thresholds)
                    if self.thresholds
                    else ()
                )
            else:
                energy = _empty_energy()
                cost = None
                carbon = None
                alerts = ()

            results.append(
                BusinessLogicResult(
                    meter_id=meter_id,
                    energy=energy,
                    cost=cost,
                    carbon=carbon,
                    alerts=tuple(alert.to_contract() for alert in alerts),
                )
            )

        return tuple(results)

    def _calculate_cost(self, frame):
        try:
            return calculate_cost_analysis(frame, self.tariff_provider)
        except MissingContextError:
            return None

    def _calculate_carbon(self, frame):
        try:
            return calculate_carbon_analysis(frame, self.carbon_provider)
        except MissingContextError:
            return None


def _empty_energy() -> EnergyAnalysis:
    return EnergyAnalysis(
        total_energy_kwh=0.0,
        solar_generation_kwh=0.0,
        grid_import_kwh=0.0,
        grid_export_kwh=0.0,
        battery_charge_kwh=0.0,
        battery_discharge_kwh=0.0,
        net_grid_energy_kwh=0.0,
    )
