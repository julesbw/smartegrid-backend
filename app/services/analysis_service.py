"""Bounded, on-demand application service for Business Logic analysis."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from app.analytics.ai.adapter import AIEngineAdapter
from app.analytics.ai.mapping import AIAnalysisContextError
from app.analytics.ai.types import AIAnalysisMode, AIExecution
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
from app.contracts.intervals import AggregationSpec, IncompleteWindowPolicy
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
class MeterAnalysisMetadata:
    analysis_status: Literal[
        "complete", "incomplete", "insufficient_history", "empty"
    ]
    source_reading_count: int
    analyzed_reading_count: int
    measurement_interval_seconds: int | None
    measurement_intervals_seconds: tuple[int, ...]
    source_coverage_seconds: int
    source_coverage_ratio: float
    analyzed_coverage_seconds: int
    window_count: int
    complete_window_count: int
    incomplete_window_count: int
    cost_status: Literal[
        "available",
        "unavailable_context",
        "insufficient_context",
        "incomplete_coverage",
        "insufficient_history",
        "empty",
    ]
    carbon_status: Literal[
        "available",
        "unavailable_context",
        "insufficient_context",
        "incomplete_coverage",
        "insufficient_history",
        "empty",
    ]


@dataclass(frozen=True)
class AnalysisOutcome:
    analysis_mode: Literal["business_logic"]
    ai_analysis_mode: Literal["retrospective_batch", "live_causal"] | None
    analysis_status: Literal["complete", "partial", "empty"]
    meter_ids: tuple[str, ...]
    start: datetime
    end: datetime
    aggregation: AggregationSpec
    source_reading_count: int
    analyzed_reading_count: int
    source_readings_by_meter: dict[str, int]
    analyzed_readings_by_meter: dict[str, int]
    metadata_by_meter: dict[str, MeterAnalysisMetadata]
    ai_status_by_meter: dict[
        str,
        Literal[
            "not_requested",
            "complete",
            "incomplete_coverage",
            "insufficient_history",
            "empty",
            "unavailable_context",
        ],
    ]
    ai_context_error_by_meter: dict[str, str | None]
    ai_results_by_meter: dict[str, AIExecution]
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
        ai_adapter: AIEngineAdapter | None = None,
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
        self.ai_adapter = ai_adapter or AIEngineAdapter()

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
        analysis_mode: Literal["business_logic"] = "business_logic",
        ai_analysis_mode: Literal["retrospective_batch", "live_causal"] | None = None,
    ) -> AnalysisOutcome:
        if analysis_mode != "business_logic":
            raise AnalysisRequestError(
                f"Unsupported analysis mode: {analysis_mode}"
            )
        if (
            ai_analysis_mode is not None
            and aggregation.interval_seconds != 3600
        ):
            raise AnalysisRequestError(
                "AI analysis requires aggregation_interval_seconds=3600"
            )
        identifiers = tuple(meter_ids)
        readings = await self.get_readings(identifiers, start, end)

        request = AnalyticsRequest(
            readings=readings,
            meter_ids=identifiers,
            start=start,
            end=end,
            aggregation=aggregation,
        )
        coverage_request = AnalyticsRequest(
            readings=readings,
            meter_ids=identifiers,
            start=start,
            end=end,
            aggregation=AggregationSpec(
                interval_seconds=aggregation.interval_seconds,
                incomplete_window_policy=IncompleteWindowPolicy.INCLUDE_PARTIAL,
            ),
        )
        coverage_windows = await asyncio.to_thread(
            self.adapter.aggregate, coverage_request
        )
        windows = (
            coverage_windows
            if aggregation.incomplete_window_policy
            == IncompleteWindowPolicy.INCLUDE_PARTIAL
            else tuple(window for window in coverage_windows if window.complete)
        )
        results = await self.adapter.analyze(request)

        source_counts = {meter_id: 0 for meter_id in identifiers}
        analyzed_counts = {meter_id: 0 for meter_id in identifiers}
        readings_by_meter = {meter_id: [] for meter_id in identifiers}
        coverage_windows_by_meter = {meter_id: [] for meter_id in identifiers}
        windows_by_meter = {meter_id: [] for meter_id in identifiers}
        for reading in readings:
            source_counts[reading.meter_id] += 1
            readings_by_meter[reading.meter_id].append(reading)
        for window in coverage_windows:
            coverage_windows_by_meter[window.meter_id].append(window)
        for window in windows:
            analyzed_counts[window.meter_id] += window.source_reading_count
            windows_by_meter[window.meter_id].append(window)

        range_seconds = (end - start).total_seconds()
        metadata_by_meter: dict[str, MeterAnalysisMetadata] = {}
        for meter_id in identifiers:
            source_for_meter = readings_by_meter[meter_id]
            coverage_for_meter = coverage_windows_by_meter[meter_id]
            complete_window_count = sum(
                window.complete for window in coverage_for_meter
            )
            incomplete_window_count = len(coverage_for_meter) - complete_window_count
            source_coverage_seconds = sum(
                reading.interval_seconds for reading in source_for_meter
            )
            source_coverage_ratio = (
                min(1.0, source_coverage_seconds / range_seconds)
                if range_seconds > 0
                else 0.0
            )
            if source_counts[meter_id] == 0:
                analysis_status = "empty"
            elif complete_window_count == 0:
                analysis_status = "insufficient_history"
            elif (
                incomplete_window_count > 0
                or analyzed_counts[meter_id] != source_counts[meter_id]
                or source_coverage_ratio < 1.0
            ):
                analysis_status = "incomplete"
            else:
                analysis_status = "complete"

            meter_result = next(
                item for item in results if item.meter_id == meter_id
            )

            def context_status(provider, available_result):
                if source_counts[meter_id] == 0:
                    return "empty"
                if complete_window_count == 0:
                    return "insufficient_history"
                if analysis_status != "complete":
                    return "incomplete_coverage"
                if provider is None:
                    return "unavailable_context"
                if available_result is None:
                    return "insufficient_context"
                return "available"

            intervals = tuple(
                sorted({reading.interval_seconds for reading in source_for_meter})
            )
            metadata_by_meter[meter_id] = MeterAnalysisMetadata(
                analysis_status=analysis_status,
                source_reading_count=source_counts[meter_id],
                analyzed_reading_count=analyzed_counts[meter_id],
                measurement_interval_seconds=(
                    intervals[0] if len(intervals) == 1 else None
                ),
                measurement_intervals_seconds=intervals,
                source_coverage_seconds=source_coverage_seconds,
                source_coverage_ratio=source_coverage_ratio,
                analyzed_coverage_seconds=sum(
                    window.coverage_seconds for window in windows_by_meter[meter_id]
                ),
                window_count=len(windows_by_meter[meter_id]),
                complete_window_count=complete_window_count,
                incomplete_window_count=incomplete_window_count,
                cost_status=context_status(
                    self.adapter.tariff_provider, meter_result.cost
                ),
                carbon_status=context_status(
                    self.adapter.carbon_provider, meter_result.carbon
                ),
            )

        analysis_statuses = [
            metadata.analysis_status for metadata in metadata_by_meter.values()
        ]
        analysis_status = (
            "empty"
            if all(item == "empty" for item in analysis_statuses)
            else "complete"
            if all(item == "complete" for item in analysis_statuses)
            else "partial"
        )

        ai_status_by_meter = {
            meter_id: "not_requested" for meter_id in identifiers
        }
        ai_context_error_by_meter: dict[str, str | None] = {
            meter_id: None for meter_id in identifiers
        }
        ai_results_by_meter: dict[str, AIExecution] = {}
        if ai_analysis_mode is not None:
            ai_mode = AIAnalysisMode(ai_analysis_mode)
            for meter_id in identifiers:
                source_for_meter = readings_by_meter[meter_id]
                if not source_for_meter:
                    ai_status_by_meter[meter_id] = "empty"
                    continue

                meter_request = AnalyticsRequest(
                    readings=tuple(source_for_meter),
                    meter_ids=(meter_id,),
                    start=start,
                    end=end,
                    aggregation=aggregation,
                )
                try:
                    executions = await self.ai_adapter.analyze_with_evidence(
                        meter_request,
                        mode=ai_mode,
                    )
                except AIAnalysisContextError as error:
                    ai_status_by_meter[meter_id] = "unavailable_context"
                    ai_context_error_by_meter[meter_id] = error.code
                    continue

                execution = executions[0]
                ai_results_by_meter[meter_id] = execution
                if execution.insufficient_history:
                    ai_status_by_meter[meter_id] = "insufficient_history"
                elif (
                    metadata_by_meter[meter_id].analysis_status != "complete"
                    or execution.incomplete_window_count > 0
                ):
                    ai_status_by_meter[meter_id] = "incomplete_coverage"
                else:
                    ai_status_by_meter[meter_id] = "complete"

        return AnalysisOutcome(
            analysis_mode=analysis_mode,
            ai_analysis_mode=ai_analysis_mode,
            analysis_status=analysis_status,
            meter_ids=identifiers,
            start=start,
            end=end,
            aggregation=aggregation,
            source_reading_count=len(readings),
            analyzed_reading_count=sum(analyzed_counts.values()),
            source_readings_by_meter=source_counts,
            analyzed_readings_by_meter=analyzed_counts,
            metadata_by_meter=metadata_by_meter,
            ai_status_by_meter=ai_status_by_meter,
            ai_context_error_by_meter=ai_context_error_by_meter,
            ai_results_by_meter=ai_results_by_meter,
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
