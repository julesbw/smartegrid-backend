"""Bounded, on-demand application service for Business Logic analysis."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from app.analytics.business.adapter import BusinessLogicAdapter
from app.analytics.business.carbon import calculate_carbon_analysis
from app.analytics.business.cost import calculate_cost_analysis
from app.analytics.business.providers import (
    CarbonProvider,
    MissingContextError,
    TariffProvider,
)
from app.analytics.business.validation import (
    telemetry_to_dataframe,
    validate_request_range,
)
from app.contracts.analytics import AnalyticsRequest, BusinessLogicResult
from app.contracts.intervals import AggregationSpec
from app.repositories.meter_repository import MeterRepository
from app.repositories.query_errors import (
    QueryLimitExceededError,
    QuerySnapshotChangedError,
)
from app.repositories.telemetry_repository import TelemetryRepository
from app.schemas.telemetry import TelemetryReading


class AnalysisRequestError(ValueError):
    """The analytical scope is invalid or outside prototype limits."""


class AnalysisTooLargeError(AnalysisRequestError):
    def __init__(self, count: int, limit: int):
        self.count = count
        self.limit = limit
        super().__init__(f"Analysis matched {count} readings; limit is {limit}")


class UnknownAnalysisMeterError(LookupError):
    pass


class NoAnalysisReadingsError(LookupError):
    pass


class AnalysisSnapshotChangedError(RuntimeError):
    pass


@dataclass(frozen=True)
class AnalysisOutcome:
    meter_ids: tuple[str, ...]
    start: datetime
    end: datetime
    aggregation: AggregationSpec
    source_reading_count: int
    analyzed_reading_count: int
    source_readings_by_meter: dict[str, int]
    analyzed_readings_by_meter: dict[str, int]
    results: tuple[BusinessLogicResult, ...]


class AnalysisService:
    """Loads a bounded telemetry snapshot and runs synchronous analysis off-loop."""

    MAX_METERS = 10
    MAX_READINGS = 10_000
    PAGE_SIZE = 1_000

    def __init__(
        self,
        telemetry_repository: TelemetryRepository,
        meter_repository: MeterRepository,
        adapter: BusinessLogicAdapter | None = None,
        *,
        tariff_provider: TariffProvider | None = None,
        carbon_provider: CarbonProvider | None = None,
        thresholds: dict[str, float] | None = None,
    ):
        self.telemetry_repository = telemetry_repository
        self.meter_repository = meter_repository
        self.adapter = adapter or BusinessLogicAdapter(
            tariff_provider=tariff_provider,
            carbon_provider=carbon_provider,
            thresholds=thresholds or {},
        )

    async def get_readings(
        self,
        meter_ids: tuple[str, ...] | list[str],
        start: datetime,
        end: datetime,
    ) -> tuple[TelemetryReading, ...]:
        """Return all readings for the scope, or reject without truncation."""

        identifiers = tuple(meter_ids)
        self._validate_scope(identifiers, start, end)

        for meter_id in identifiers:
            if await self.meter_repository.get_by_id(meter_id) is None:
                raise UnknownAnalysisMeterError(f"Unknown meter: {meter_id}")

        snapshot_query = getattr(
            self.telemetry_repository,
            "get_analysis_readings_snapshot",
            None,
        )
        if snapshot_query is not None:
            try:
                return tuple(
                    await snapshot_query(
                        identifiers,
                        start,
                        end,
                        max_readings=self.MAX_READINGS,
                        page_size=self.PAGE_SIZE,
                    )
                )
            except QueryLimitExceededError as error:
                raise AnalysisTooLargeError(error.count, error.limit) from error
            except QuerySnapshotChangedError as error:
                raise AnalysisSnapshotChangedError(str(error)) from error

        return await self._get_readings_with_repository_pages(
            identifiers, start, end
        )

    @classmethod
    def _validate_scope(
        cls,
        meter_ids: tuple[str, ...],
        start: datetime,
        end: datetime,
    ) -> None:
        if not meter_ids:
            raise AnalysisRequestError("At least one meter is required")
        if len(meter_ids) > cls.MAX_METERS:
            raise AnalysisRequestError(
                f"At most {cls.MAX_METERS} meters may be analyzed"
            )
        if any(not isinstance(meter_id, str) or not meter_id.strip() for meter_id in meter_ids):
            raise AnalysisRequestError("Meter IDs must be non-empty strings")
        if len(set(meter_ids)) != len(meter_ids):
            raise AnalysisRequestError("Duplicate meter IDs are not allowed")
        validate_request_range(start, end)

    async def _get_readings_with_repository_pages(
        self,
        meter_ids: tuple[str, ...],
        start: datetime,
        end: datetime,
    ) -> tuple[TelemetryReading, ...]:
        counts = {
            meter_id: await self.telemetry_repository.count(
                meter_id=meter_id,
                start=start,
                end=end,
            )
            for meter_id in meter_ids
        }
        total = sum(counts.values())
        if total > self.MAX_READINGS:
            raise AnalysisTooLargeError(total, self.MAX_READINGS)

        readings: list[TelemetryReading] = []
        for meter_id in meter_ids:
            expected = counts[meter_id]
            offset = 0
            while offset < expected:
                page_size = min(self.PAGE_SIZE, expected - offset)
                page = await self.telemetry_repository.get_readings(
                    meter_id=meter_id,
                    start=start,
                    end=end,
                    limit=page_size,
                    offset=offset,
                )
                if len(page) != page_size:
                    raise AnalysisSnapshotChangedError(
                        "Telemetry changed while the analysis was being read; retry"
                    )
                readings.extend(page)
                offset += len(page)

            if await self.telemetry_repository.count(
                meter_id=meter_id,
                start=start,
                end=end,
            ) != expected:
                raise AnalysisSnapshotChangedError(
                    "Telemetry changed while the analysis was being read; retry"
                )

        readings.sort(key=lambda reading: (reading.timestamp, reading.meter_id))
        return tuple(readings)

    async def analyze(
        self,
        meter_ids: tuple[str, ...] | list[str],
        start: datetime,
        end: datetime,
        aggregation: AggregationSpec,
    ) -> AnalysisOutcome:
        identifiers = tuple(meter_ids)
        readings = await self.get_readings(identifiers, start, end)
        if not readings:
            raise NoAnalysisReadingsError("No readings match this analysis scope")

        request = AnalyticsRequest(
            readings=readings,
            meter_ids=identifiers,
            start=start,
            end=end,
            aggregation=aggregation,
        )
        windows = await asyncio.to_thread(self.adapter.aggregate, request)
        results = await self.adapter.analyze(request)

        source_counts = {meter_id: 0 for meter_id in identifiers}
        analyzed_counts = {meter_id: 0 for meter_id in identifiers}
        for reading in readings:
            source_counts[reading.meter_id] += 1
        for window in windows:
            analyzed_counts[window.meter_id] += window.source_reading_count

        return AnalysisOutcome(
            meter_ids=identifiers,
            start=start,
            end=end,
            aggregation=aggregation,
            source_reading_count=len(readings),
            analyzed_reading_count=sum(analyzed_counts.values()),
            source_readings_by_meter=source_counts,
            analyzed_readings_by_meter=analyzed_counts,
            results=results,
        )

    async def contextual_metrics(
        self,
        readings: tuple[TelemetryReading, ...] | list[TelemetryReading],
    ):
        """Compute complete cost/carbon totals or return unavailable values."""

        materialized = tuple(readings)
        if not materialized:
            return None, None
        return await asyncio.to_thread(
            self._calculate_contextual_metrics,
            materialized,
        )

    def _calculate_contextual_metrics(self, readings: tuple[TelemetryReading, ...]):
        frame = telemetry_to_dataframe(readings)
        try:
            cost = calculate_cost_analysis(frame, self.adapter.tariff_provider)
        except MissingContextError:
            cost = None
        try:
            carbon = calculate_carbon_analysis(frame, self.adapter.carbon_provider)
        except MissingContextError:
            carbon = None
        return cost, carbon

    async def generate_report(
        self,
        *,
        meter_ids: tuple[str, ...] | list[str],
        start: datetime,
        end: datetime,
        output_path: str | Path,
        format: Literal["csv", "pdf"],
    ) -> str:
        """Generate a caller-requested report without a job or MQTT dependency."""

        if format not in {"csv", "pdf"}:
            raise AnalysisRequestError("Report format must be csv or pdf")
        readings = await self.get_readings(meter_ids, start, end)
        if not readings:
            raise NoAnalysisReadingsError("No readings match this report scope")
        frame = await asyncio.to_thread(telemetry_to_dataframe, readings)
        start_date = start.date()
        end_date = end.date()
        kwargs = {
            "data": frame,
            "start_date": start_date,
            "end_date": end_date,
            "output_path": output_path,
            "tariff_provider": self.adapter.tariff_provider,
            "carbon_provider": self.adapter.carbon_provider,
        }
        if format == "csv":
            from app.analytics.business.reports import generate_csv_report

            return await asyncio.to_thread(generate_csv_report, **kwargs)

        from app.analytics.business.reports import generate_pdf_report

        return await asyncio.to_thread(
            generate_pdf_report,
            **kwargs,
            thresholds=self.adapter.thresholds,
        )
