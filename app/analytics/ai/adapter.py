"""Async adapter conforming to the Phase 1 ``AIEnginePort``."""

from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Any

import pandas as pd

from app.analytics.ai.engine import analyze_hourly
from app.analytics.ai.mapping import map_request_to_hourly_batches
from app.analytics.ai.types import (
    AIAnalysisMode,
    AIExecution,
    AIInputBatch,
)
from app.contracts.analytics import (
    AIAnalysisResult,
    AIAnalysisSummary,
    AIDailyTrend,
    AIHourlyProfile,
    AIConsumptionTrend,
    AILoadShifting,
    AnalyticsRequest,
    Recommendation,
)


class AIEngineAdapter:
    """Run one isolated hourly AI execution context per meter."""

    def __init__(
        self,
        mode: AIAnalysisMode = AIAnalysisMode.RETROSPECTIVE_BATCH,
    ):
        self.mode = mode

    async def analyze(
        self,
        request: AnalyticsRequest,
    ) -> tuple[AIAnalysisResult, ...]:
        """Conform to ``AIEnginePort`` without blocking the event loop."""

        executions = await self.analyze_with_evidence(request)
        return tuple(execution.result for execution in executions)

    async def analyze_with_evidence(
        self,
        request: AnalyticsRequest,
        *,
        mode: AIAnalysisMode | None = None,
    ) -> tuple[AIExecution, ...]:
        """Internal integration path retaining identity and coverage evidence."""

        return await asyncio.to_thread(
            self._analyze_with_evidence_sync,
            request,
            mode or self.mode,
        )

    def _analyze_with_evidence_sync(
        self,
        request: AnalyticsRequest,
        mode: AIAnalysisMode,
    ) -> tuple[AIExecution, ...]:
        batches = map_request_to_hourly_batches(request)
        return tuple(
            self._execute_batch(batch, request.flexible_load_kwh, mode)
            for batch in batches
        )

    def _execute_batch(
        self,
        batch: AIInputBatch,
        flexible_load: float,
        mode: AIAnalysisMode,
    ) -> AIExecution:
        if batch.complete_window_count == 0:
            result = _insufficient_result(batch)
            internal_alerts = ()
            has_established_baseline = False
        else:
            output = analyze_hourly(
                batch.frame,
                meter_id=batch.meter_id,
                flexible_load=flexible_load,
                mode=mode,
            )
            result = _map_engine_output(
                batch,
                output,
            )
            internal_alerts = output.alerts
            has_established_baseline = bool(
                output.results["baseline"].notna().any()
            )

        return AIExecution(
            result_id=_stable_result_id(batch, mode),
            meter_id=batch.meter_id,
            mode=mode,
            source_interval_seconds=batch.source_interval_seconds,
            analysis_interval_seconds=batch.analysis_interval_seconds,
            source_reading_count=batch.source_reading_count,
            complete_window_count=batch.complete_window_count,
            incomplete_window_count=batch.incomplete_window_count,
            insufficient_history=(
                batch.insufficient_history
                or batch.complete_window_count == 0
                or not has_established_baseline
            ),
            alert_ids=tuple(alert.alert_id for alert in internal_alerts),
            result=result,
        )


def _stable_result_id(batch: AIInputBatch, mode: AIAnalysisMode) -> str:
    frame = batch.frame
    rows = []
    if isinstance(frame, pd.DataFrame):
        for row in frame.itertuples(index=False):
            values = row._asdict()
            rows.append({
                "timestamp": values["timestamp"].isoformat(),
                "energy_kwh": float(values["energy_kwh"]),
                "occupied": bool(values["occupied"]),
            })
    payload = json.dumps(
        {
            "algorithm": "smartegrid-ai-rules-v1",
            "meter_id": batch.meter_id,
            "mode": mode.value,
            "start": batch.start.isoformat(),
            "end": batch.end.isoformat(),
            "source_interval_seconds": batch.source_interval_seconds,
            "analysis_interval_seconds": batch.analysis_interval_seconds,
            "source_reading_count": batch.source_reading_count,
            "complete_window_count": batch.complete_window_count,
            "incomplete_window_count": batch.incomplete_window_count,
            "insufficient_history": batch.insufficient_history,
            "rows": rows,
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _map_engine_output(batch: AIInputBatch, output) -> AIAnalysisResult:
    results = output.results
    total_energy = float(results["energy_kwh"].sum())
    total_wasted = float(results["wasted_kwh"].sum())
    summary = AIAnalysisSummary(
        total_readings=len(results),
        total_energy_kwh=round(total_energy, 2),
        total_anomalies=int(results["anomaly"].sum()),
        total_spikes=int(results["spike"].sum()),
        abnormal_spikes=int(results["abnormal_spike"].sum()),
        normal_peaks=int(results["normal_peak"].sum()),
        wastage_events=int(results["wastage_event"].nunique()),
        wastage_hours=int(results["wastage"].sum()),
        potential_wasted_kwh=round(total_wasted, 2),
        wastage_percentage=(
            round(total_wasted / total_energy * 100, 2)
            if total_energy > 0 else 0.0
        ),
        total_alerts=len(output.alerts),
        total_recommendations=len(output.recommendations),
    )

    hourly_profile = tuple(
        AIHourlyProfile(
            hour=int(values["hour"]),
            average_kwh=float(values["average_kwh"]),
            median_kwh=float(values["median_kwh"]),
            observations=int(values["observations"]),
            classification=str(values["classification"]),
        )
        for values in (
            row._asdict()
            for row in output.hourly_profile.itertuples(index=False)
        )
    )
    daily_trends = tuple(
        AIDailyTrend(
            date=str(values["date"]),
            energy_kwh=float(values["energy_kwh"]),
        )
        for values in (
            row._asdict()
            for row in output.daily_trends.itertuples(index=False)
        )
    )
    consumption_trends = tuple(
        AIConsumptionTrend(
            timestamp=values["timestamp"].to_pydatetime(),
            energy_kwh=float(values["energy_kwh"]),
            occupied=bool(values["occupied"]),
            baseline=_nullable_float(values["baseline"]),
            anomaly=bool(values["anomaly"]),
            spike=bool(values["spike"]),
            abnormal_spike=bool(values["abnormal_spike"]),
            wastage=bool(values["wastage"]),
        )
        for values in (
            row._asdict()
            for row in results.itertuples(index=False)
        )
    )
    load_shifting = _map_load_shifting(output.load_shifting)
    recommendations = tuple(
        Recommendation(
            category=str(item["category"]),
            priority=str(item["priority"]),
            message=str(item["message"]),
            potential_savings_kwh=_nullable_float(
                item.get("potential_savings_kwh")
            ),
            peak_reduction_percentage=_nullable_float(
                item.get("peak_reduction_percentage")
            ),
        )
        for item in output.recommendations
    )
    return AIAnalysisResult(
        meter_id=batch.meter_id,
        summary=summary,
        hourly_profile=hourly_profile,
        daily_trends=daily_trends,
        consumption_trends=consumption_trends,
        load_shifting=load_shifting,
        recommendations=recommendations,
        alerts=tuple(alert.to_contract() for alert in output.alerts),
    )


def _map_load_shifting(value: dict | None) -> AILoadShifting | None:
    if value is None:
        return None
    return AILoadShifting(
        from_hour=int(value["from_hour"]),
        to_hour=int(value["to_hour"]),
        shifted_kwh=float(value["shifted_kwh"]),
        original_peak=float(value["original_peak"]),
        new_peak=float(value["new_peak"]),
        peak_reduction=float(value["peak_reduction"]),
        reduction_percentage=float(value["reduction_percentage"]),
        recommendation=str(value["recommendation"]),
    )


def _nullable_float(value: Any) -> float | None:
    if value is None or pd.isna(value):
        return None
    return float(value)


def _insufficient_result(batch: AIInputBatch) -> AIAnalysisResult:
    recommendation = Recommendation(
        category="Insufficient Data",
        priority="LOW",
        message=(
            "No complete hourly history is available for AI analysis. "
            "No readings were classified as normal."
        ),
    )
    return AIAnalysisResult(
        meter_id=batch.meter_id,
        summary=AIAnalysisSummary(
            total_readings=0,
            total_energy_kwh=0.0,
            total_anomalies=0,
            total_spikes=0,
            abnormal_spikes=0,
            normal_peaks=0,
            wastage_events=0,
            wastage_hours=0,
            potential_wasted_kwh=0.0,
            wastage_percentage=0.0,
            total_alerts=0,
            total_recommendations=1,
        ),
        hourly_profile=(),
        daily_trends=(),
        consumption_trends=(),
        load_shifting=None,
        recommendations=(recommendation,),
        alerts=(),
    )
