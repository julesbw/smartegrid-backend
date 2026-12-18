import asyncio
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import FastAPI
from sqlalchemy import insert

from app.analytics.business.adapter import BusinessLogicAdapter
from app.analytics.business.providers import (
    CarbonQuote,
    MappingCarbonProvider,
    MappingTariffProvider,
    TariffQuote,
)
from app.contracts.intervals import AggregationSpec
from app.api.dependencies import get_analysis_service, get_telemetry_service
from app.api.v1.endpoints.analysis import router as analysis_router
from app.api.v1.endpoints.telemetry import router as telemetry_router
from app.core.config import BUILDING_METADATA_PATH
from app.db.engine import create_database
from app.db.metadata import initialize_meter_metadata
from app.db.models import TelemetryRecord
from app.repositories.sqlalchemy_meter_repository import SQLAlchemyMeterRepository
from app.repositories.sqlalchemy_telemetry_repository import (
    SQLAlchemyTelemetryRepository,
)
from app.schemas.telemetry import TelemetryReading
from app.services.analysis_service import (
    AnalysisService,
    AnalysisTooLargeError,
)
from app.services.summary_service import EnergySummaryService
from app.services.telemetry_service import TelemetryService
from tests.test_telemetry_repository import create_reading


ROOT = Path(__file__).resolve().parents[1]


def run_migration(database_url: str) -> None:
    environment = os.environ.copy()
    environment["DATABASE_URL"] = database_url
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=ROOT,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )


class TestPersistentAnalysisAPI(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp_directory = tempfile.TemporaryDirectory(
            prefix="smartegrid-analysis-api-"
        )
        self.database_path = Path(self.temp_directory.name) / "analysis.db"
        self.database_url = f"sqlite+aiosqlite:///{self.database_path}"
        run_migration(self.database_url)
        self.database = create_database(self.database_url)
        await initialize_meter_metadata(
            self.database.sessions, BUILDING_METADATA_PATH
        )
        self.meters = SQLAlchemyMeterRepository(self.database.sessions)
        self.readings = SQLAlchemyTelemetryRepository(self.database.sessions)
        self.service = AnalysisService(self.readings, self.meters)

        self.app = FastAPI()
        self.app.include_router(analysis_router, prefix="/api/v1")
        self.app.include_router(telemetry_router, prefix="/api/v1")
        self.app.dependency_overrides[get_analysis_service] = lambda: self.service
        self.app.dependency_overrides[get_telemetry_service] = lambda: TelemetryService(
            self.readings, self.meters
        )
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app),
            base_url="http://test",
        )

    async def asyncTearDown(self):
        await self.client.aclose()
        await self.database.dispose()
        self.temp_directory.cleanup()

    @staticmethod
    def request_body(
        meter_ids=("M001",),
        start="2026-01-01T00:00:00",
        end="2026-01-01T01:00:00",
        interval=900,
        policy="include_partial",
    ):
        return {
            "meter_ids": list(meter_ids),
            "start": start,
            "end": end,
            "aggregation_interval_seconds": interval,
            "incomplete_window_policy": policy,
        }

    async def add_reading(self, meter_id="M001", timestamp="2026-01-01T00:00:00"):
        reading = create_reading(meter_id=meter_id, timestamp=timestamp)
        self.assertTrue(await self.readings.save(reading))
        return reading

    async def add_ai_hourly_reading(
        self,
        meter_id: str,
        timestamp: datetime,
        energy_kwh: float,
        occupancy: int | None,
    ):
        reading = create_reading(
            meter_id=meter_id,
            timestamp=timestamp.isoformat(),
            power_w=energy_kwh * 1000,
        ).model_copy(
            update={
                "interval_seconds": 3600,
                "energy_kwh": energy_kwh,
                "grid_import_kwh": energy_kwh,
                "occupancy": occupancy,
            }
        )
        self.assertTrue(await self.readings.save(reading))
        return reading

    async def add_many(self, meter_id: str, count: int) -> None:
        base = create_reading(meter_id=meter_id)
        row = base.model_dump()
        start = base.timestamp
        rows = [
            {
                **row,
                "timestamp": start + timedelta(minutes=15 * index),
            }
            for index in range(count)
        ]
        async with self.database.sessions() as session:
            async with session.begin():
                await session.execute(insert(TelemetryRecord), rows)

    async def test_persistent_analysis_is_typed_meter_scoped_and_read_only(self):
        await self.add_reading("M001", "2026-01-01T00:00:00")
        await self.add_reading("M001", "2026-01-01T00:15:00")
        await self.add_reading("M002", "2026-01-01T00:00:00")
        await self.add_reading("M002", "2026-01-01T00:30:00")
        await self.add_reading("M003", "2026-01-01T00:00:00")
        before = await self.readings.count()

        response = await self.client.post(
            "/api/v1/analysis",
            json=self.request_body(
                meter_ids=("M001", "M002"), end="2026-01-01T00:30:00"
            ),
        )

        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["source_reading_count"], 3)
        self.assertEqual(body["analyzed_reading_count"], 3)
        self.assertEqual([item["meter_id"] for item in body["results"]], ["M001", "M002"])
        self.assertTrue(all(item["cost"] is None for item in body["results"]))
        self.assertTrue(all(item["carbon"] is None for item in body["results"]))
        self.assertTrue(all("anomaly" not in item for item in body["results"]))
        self.assertEqual(body["analysis_mode"], "business_logic")
        self.assertEqual(body["analysis_interval_seconds"], 900)
        self.assertEqual(body["results"][0]["measurement_interval_seconds"], 900)
        self.assertEqual(
            body["results"][0]["measurement_intervals_seconds"], [900]
        )
        self.assertEqual(
            body["results"][0]["cost_status"], "unavailable_context"
        )
        self.assertEqual(await self.readings.count(), before)

    async def test_persistent_ai_analysis_exposes_typed_modes_findings_and_ids(self):
        start = datetime(2026, 1, 1)
        for day in range(4):
            for hour in range(2):
                timestamp = start + timedelta(days=day, hours=hour)
                await self.add_ai_hourly_reading(
                    "M001",
                    timestamp,
                    10.0 if day == 3 and hour == 1 else 1.0,
                    occupancy=1,
                )
                await self.add_ai_hourly_reading(
                    "M002",
                    timestamp,
                    10.0 if day == 3 else 1.0,
                    occupancy=0,
                )
        before = await self.readings.count()
        self.service = AnalysisService(
            self.readings,
            self.meters,
            adapter=BusinessLogicAdapter(thresholds={"power_w": 5000}),
        )
        request = self.request_body(
            meter_ids=("M001", "M002"),
            start="2026-01-01T00:00:00",
            end="2026-01-05T00:00:00",
            interval=3600,
            policy="include_partial",
        )
        request["ai_analysis_mode"] = "retrospective_batch"

        response = await self.client.post("/api/v1/analysis", json=request)

        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["analysis_mode"], "business_logic")
        self.assertEqual(body["ai_analysis_mode"], "retrospective_batch")
        self.assertEqual(body["analysis_status"], "partial")
        self.assertEqual(
            [item["ai_status"] for item in body["results"]],
            ["incomplete_coverage", "incomplete_coverage"],
        )

        occupied = body["results"][0]
        occupied_ai = occupied["ai_analysis"]
        self.assertEqual(occupied_ai["meter_id"], "M001")
        self.assertEqual(occupied_ai["ai_analysis_mode"], "retrospective_batch")
        self.assertEqual(occupied_ai["source_reading_count"], 8)
        self.assertTrue(occupied_ai["hourly_profile"])
        self.assertTrue(
            all(item["meter_id"] == "M001" for item in occupied_ai["hourly_profile"])
        )
        self.assertTrue(
            any(
                finding["finding_type"] == "spike"
                for trend in occupied_ai["consumption_trends"]
                for finding in trend["findings"]
            )
        )
        self.assertTrue(occupied["alerts"])
        self.assertTrue(
            all(
                alert["alert_source"] == "business_logic_threshold"
                for alert in occupied["alerts"]
            )
        )
        self.assertTrue(occupied_ai["alerts"])
        self.assertTrue(
            all(
                alert["alert_source"] == "ai_engine"
                and alert["meter_id"] == "M001"
                for alert in occupied_ai["alerts"]
            )
        )
        self.assertTrue(occupied_ai["recommendations"])
        self.assertTrue(
            all(
                item["recommendation_id"] and item["meter_id"] == "M001"
                for item in occupied_ai["recommendations"]
            )
        )

        unoccupied = body["results"][1]["ai_analysis"]
        self.assertGreater(unoccupied["summary"]["wastage_events"], 0)
        self.assertTrue(any(item["wastage"] for item in unoccupied["consumption_trends"]))
        self.assertTrue(
            any(item["category"] == "Energy Wastage" for item in unoccupied["recommendations"])
        )

        repeated = await self.client.post("/api/v1/analysis", json=request)
        self.assertEqual(repeated.status_code, 200, repeated.text)
        repeated_occupied = repeated.json()["results"][0]["ai_analysis"]
        self.assertEqual(repeated.json()["analysis_id"], body["analysis_id"])
        self.assertEqual(repeated_occupied["result_id"], occupied_ai["result_id"])
        self.assertEqual(
            [item["finding_id"] for trend in repeated_occupied["consumption_trends"] for item in trend["findings"]],
            [item["finding_id"] for trend in occupied_ai["consumption_trends"] for item in trend["findings"]],
        )

        live_request = {**request, "ai_analysis_mode": "live_causal"}
        live = await self.client.post("/api/v1/analysis", json=live_request)
        self.assertEqual(live.status_code, 200, live.text)
        self.assertEqual(live.json()["analysis_mode"], "business_logic")
        self.assertEqual(live.json()["ai_analysis_mode"], "live_causal")
        live_ai = live.json()["results"][1]["ai_analysis"]
        self.assertEqual(live_ai["hourly_profile"], [])
        self.assertIsNone(live_ai["load_shifting"])
        self.assertEqual(live_ai["recommendations"], [])
        self.assertFalse(any(item["wastage"] for item in live_ai["consumption_trends"]))
        self.assertEqual(await self.readings.count(), before)

    async def test_ai_analysis_states_cover_empty_history_and_unavailable_context(self):
        empty = await self.client.post(
            "/api/v1/analysis",
            json={
                **self.request_body(
                    start="2027-01-01T00:00:00",
                    end="2027-01-01T01:00:00",
                    interval=3600,
                ),
                "ai_analysis_mode": "retrospective_batch",
            },
        )
        self.assertEqual(empty.status_code, 200, empty.text)
        empty_result = empty.json()["results"][0]
        self.assertEqual(empty_result["ai_status"], "empty")
        self.assertIsNone(empty_result["ai_analysis"])

        for hour in range(96):
            await self.add_ai_hourly_reading(
                "M003",
                datetime(2026, 1, 1) + timedelta(hours=hour),
                1.0,
                occupancy=1,
            )
        complete = await self.client.post(
            "/api/v1/analysis",
            json={
                **self.request_body(
                    meter_ids=("M003",),
                    start="2026-01-01T00:00:00",
                    end="2026-01-05T00:00:00",
                    interval=3600,
                ),
                "ai_analysis_mode": "retrospective_batch",
            },
        )
        self.assertEqual(complete.status_code, 200, complete.text)
        complete_result = complete.json()["results"][0]
        self.assertEqual(complete_result["analysis_status"], "complete")
        self.assertEqual(complete_result["ai_status"], "complete")
        self.assertEqual(
            complete_result["ai_analysis"]["complete_window_count"], 96
        )

        await self.add_ai_hourly_reading(
            "M001", datetime(2026, 1, 1), 1.0, occupancy=1
        )
        insufficient = await self.client.post(
            "/api/v1/analysis",
            json={
                **self.request_body(
                    start="2026-01-01T00:00:00",
                    end="2026-01-01T01:00:00",
                    interval=3600,
                ),
                "ai_analysis_mode": "retrospective_batch",
            },
        )
        self.assertEqual(insufficient.status_code, 200, insufficient.text)
        insufficient_result = insufficient.json()["results"][0]
        self.assertEqual(insufficient_result["ai_status"], "insufficient_history")
        self.assertTrue(insufficient_result["ai_analysis"]["insufficient_history"])
        self.assertEqual(
            insufficient_result["ai_analysis"]["recommendations"][0]["category"],
            "Insufficient Data",
        )

        unsupported_interval = create_reading(
            meter_id="M002",
            timestamp="2026-01-01T00:00:00",
        ).model_copy(update={"interval_seconds": 1800})
        self.assertTrue(await self.readings.save(unsupported_interval))
        unavailable = await self.client.post(
            "/api/v1/analysis",
            json={
                **self.request_body(
                    meter_ids=("M002",),
                    start="2026-01-01T00:00:00",
                    end="2026-01-01T01:00:00",
                    interval=3600,
                ),
                "ai_analysis_mode": "retrospective_batch",
            },
        )
        self.assertEqual(unavailable.status_code, 200, unavailable.text)
        unavailable_result = unavailable.json()["results"][0]
        self.assertEqual(unavailable_result["ai_status"], "unavailable_context")
        self.assertEqual(
            unavailable_result["ai_status_reason"],
            "unsupported_measurement_interval",
        )
        self.assertIsNone(unavailable_result["ai_analysis"])

        wrong_interval = await self.client.post(
            "/api/v1/analysis",
            json={
                **self.request_body(interval=900),
                "ai_analysis_mode": "retrospective_batch",
            },
        )
        self.assertEqual(wrong_interval.status_code, 422)

    async def test_ai_execution_does_not_block_the_event_loop(self):
        for hour in range(4):
            await self.add_ai_hourly_reading(
                "M001",
                datetime(2026, 1, 1) + timedelta(hours=hour),
                1.0,
                occupancy=1,
            )

        from app.analytics.ai.adapter import analyze_hourly

        def slow_engine(*args, **kwargs):
            time.sleep(0.05)
            return analyze_hourly(*args, **kwargs)

        request = {
            **self.request_body(
                start="2026-01-01T00:00:00",
                end="2026-01-01T04:00:00",
                interval=3600,
            ),
            "ai_analysis_mode": "live_causal",
        }
        with patch(
            "app.analytics.ai.adapter.analyze_hourly",
            side_effect=slow_engine,
        ):
            task = asyncio.create_task(
                self.client.post("/api/v1/analysis", json=request)
            )
            loop_ticks = 0
            while not task.done():
                loop_ticks += 1
                await asyncio.sleep(0.005)
            response = await task

        self.assertEqual(response.status_code, 200, response.text)
        self.assertGreaterEqual(loop_ticks, 3)

    async def test_rest_readings_and_latest_expose_persisted_measurement_interval(self):
        reading = create_reading(timestamp="2026-01-01T00:00:00")
        reading.interval_seconds = 3600
        self.assertTrue(await self.readings.save(reading))

        historical = await self.client.get(
            "/api/v1/readings",
            params={
                "meter_id": "M001",
                "start": "2026-01-01T00:00:00",
                "end": "2026-01-01T01:00:00",
            },
        )
        latest = await self.client.get("/api/v1/meters/latest")

        self.assertEqual(historical.status_code, 200, historical.text)
        self.assertEqual(historical.json()["data"][0]["interval_seconds"], 3600)
        self.assertEqual(latest.status_code, 200, latest.text)
        self.assertEqual(latest.json()["data"][0]["interval_seconds"], 3600)

    async def test_historical_api_preserves_microsecond_half_open_boundaries(self):
        for timestamp in (
            "2026-01-01T00:00:00.000001",
            "2026-01-01T00:00:00.000002",
            "2026-01-01T00:00:00.000003",
            "2026-01-01T00:00:00.000004",
        ):
            await self.add_reading("M001", timestamp)

        response = await self.client.get(
            "/api/v1/readings",
            params={
                "meter_id": "M001",
                "start": "2026-01-01T00:00:00.000002",
                "end": "2026-01-01T00:00:00.000004",
                "limit": 10,
            },
        )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            [item["timestamp"] for item in response.json()["data"]],
            [
                "2026-01-01T00:00:00.000002",
                "2026-01-01T00:00:00.000003",
            ],
        )

    async def test_analysis_preserves_microsecond_exclusive_end_boundary(self):
        first = create_reading(timestamp="2026-01-01T00:00:00.000001")
        first.interval_seconds = 1
        at_end = create_reading(timestamp="2026-01-01T00:00:01.000001")
        at_end.interval_seconds = 1
        self.assertTrue(await self.readings.save(first))
        self.assertTrue(await self.readings.save(at_end))

        response = await self.client.post(
            "/api/v1/analysis",
            json=self.request_body(
                start="2026-01-01T00:00:00.000001",
                end="2026-01-01T00:00:01.000001",
                interval=3600,
                policy="include_partial",
            ),
        )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["source_reading_count"], 1)
        self.assertEqual(
            response.json()["results"][0]["measurement_interval_seconds"], 1
        )

    async def test_explicit_provider_coverage_produces_cost_and_carbon_results(self):
        first = await self.add_reading("M001", "2026-01-01T00:00:00")
        second = await self.add_reading("M001", "2026-01-01T00:15:00")
        keys = [
            (reading.meter_id, reading.timestamp)
            for reading in (first, second)
        ]
        adapter = BusinessLogicAdapter(
            tariff_provider=MappingTariffProvider(
                {key: TariffQuote("peak", 0.2, 0.05) for key in keys}
            ),
            carbon_provider=MappingCarbonProvider(
                {key: CarbonQuote(factor_kg_co2e_per_kwh=0.4) for key in keys}
            ),
            thresholds={"power_w": 100},
        )
        self.service = AnalysisService(self.readings, self.meters, adapter=adapter)

        response = await self.client.post(
            "/api/v1/analysis",
            json=self.request_body(end="2026-01-01T00:30:00"),
        )

        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()["results"][0]
        self.assertTrue(response.json()["analysis_id"])
        self.assertTrue(result["result_id"])
        self.assertIsNotNone(result["cost"])
        self.assertIsNotNone(result["carbon"])
        self.assertGreater(result["carbon"]["carbon_emissions_kg_co2e"], 0)
        self.assertTrue(result["alerts"])
        self.assertTrue(
            all(alert["alert_type"].startswith("threshold_") for alert in result["alerts"])
        )
        self.assertTrue(all(alert["alert_id"] for alert in result["alerts"]))
        self.assertTrue(
            all(alert["meter_id"] == "M001" for alert in result["alerts"])
        )
        self.assertTrue(
            all(
                alert["alert_source"] == "business_logic_threshold"
                for alert in result["alerts"]
            )
        )
        self.assertNotIn("anomaly", result)

        repeated = await self.client.post(
            "/api/v1/analysis",
            json=self.request_body(end="2026-01-01T00:30:00"),
        )
        self.assertEqual(repeated.status_code, 200, repeated.text)
        self.assertEqual(repeated.json()["analysis_id"], response.json()["analysis_id"])
        self.assertEqual(
            repeated.json()["results"][0]["result_id"], result["result_id"]
        )
        self.assertEqual(
            [alert["alert_id"] for alert in repeated.json()["results"][0]["alerts"]],
            [alert["alert_id"] for alert in result["alerts"]],
        )

    async def test_partial_provider_coverage_keeps_entire_result_null(self):
        first = await self.add_reading("M001", "2026-01-01T00:00:00")
        second = await self.add_reading("M001", "2026-01-01T00:15:00")
        key = (first.meter_id, first.timestamp)
        adapter = BusinessLogicAdapter(
            tariff_provider=MappingTariffProvider(
                {key: TariffQuote("peak", 0.2, 0.05)}
            ),
            carbon_provider=MappingCarbonProvider(
                {key: CarbonQuote(factor_kg_co2e_per_kwh=0.4)}
            ),
        )
        self.service = AnalysisService(self.readings, self.meters, adapter=adapter)

        response = await self.client.post(
            "/api/v1/analysis",
            json=self.request_body(end="2026-01-01T00:30:00"),
        )

        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()["results"][0]
        self.assertIsNone(result["cost"])
        self.assertIsNone(result["carbon"])
        self.assertEqual(result["cost_status"], "insufficient_context")
        self.assertEqual(result["carbon_status"], "insufficient_context")

    async def test_insufficient_history_and_mixed_measurement_intervals_are_explicit(self):
        short = create_reading(timestamp="2026-01-01T00:00:00")
        self.assertTrue(await self.readings.save(short))

        insufficient = await self.client.post(
            "/api/v1/analysis",
            json=self.request_body(
                start="2026-01-01T00:00:00",
                end="2026-01-01T01:00:00",
                interval=3600,
                policy="exclude",
            ),
        )

        self.assertEqual(insufficient.status_code, 200, insufficient.text)
        result = insufficient.json()["results"][0]
        self.assertEqual(result["analysis_status"], "insufficient_history")
        self.assertEqual(result["source_reading_count"], 1)
        self.assertEqual(result["analyzed_reading_count"], 0)
        self.assertEqual(result["measurement_interval_seconds"], 900)
        self.assertEqual(result["incomplete_window_count"], 1)
        self.assertEqual(result["cost_status"], "insufficient_history")
        self.assertIsNone(result["cost"])

        hourly = create_reading(timestamp="2026-01-01T01:00:00")
        hourly.interval_seconds = 3600
        self.assertTrue(await self.readings.save(hourly))
        mixed = await self.client.post(
            "/api/v1/analysis",
            json=self.request_body(
                start="2026-01-01T00:00:00",
                end="2026-01-01T02:00:00",
                interval=3600,
                policy="include_partial",
            ),
        )

        self.assertEqual(mixed.status_code, 200, mixed.text)
        mixed_result = mixed.json()["results"][0]
        self.assertEqual(mixed_result["analysis_status"], "incomplete")
        self.assertIsNone(mixed_result["measurement_interval_seconds"])
        self.assertEqual(mixed_result["measurement_intervals_seconds"], [900, 3600])
        self.assertEqual(mixed_result["complete_window_count"], 1)
        self.assertEqual(mixed_result["incomplete_window_count"], 1)
        self.assertEqual(mixed_result["source_coverage_seconds"], 4500)
        self.assertEqual(mixed_result["source_coverage_ratio"], 0.625)
        self.assertEqual(mixed_result["cost_status"], "incomplete_coverage")

    async def test_export_without_compensation_policy_keeps_cost_null(self):
        reading = create_reading()
        reading.grid_export_kwh = 0.1
        self.assertTrue(await self.readings.save(reading))
        key = (reading.meter_id, reading.timestamp)
        adapter = BusinessLogicAdapter(
            tariff_provider=MappingTariffProvider(
                {key: TariffQuote("peak", 0.2)}
            ),
            carbon_provider=MappingCarbonProvider(
                {key: CarbonQuote(factor_kg_co2e_per_kwh=0.4)}
            ),
        )
        self.service = AnalysisService(self.readings, self.meters, adapter=adapter)

        response = await self.client.post(
            "/api/v1/analysis",
            json=self.request_body(end="2026-01-01T00:15:00"),
        )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsNone(response.json()["results"][0]["cost"])
        self.assertIsNotNone(response.json()["results"][0]["carbon"])

    async def test_invalid_ranges_duplicate_ids_and_unknown_meters(self):
        duplicate = await self.client.post(
            "/api/v1/analysis",
            json=self.request_body(meter_ids=("M001", "M001")),
        )
        self.assertEqual(duplicate.status_code, 422)

        aware = await self.client.post(
            "/api/v1/analysis",
            json=self.request_body(start="2026-01-01T00:00:00Z"),
        )
        self.assertEqual(aware.status_code, 422)

        unsupported_mode = await self.client.post(
            "/api/v1/analysis",
            json={**self.request_body(), "analysis_mode": "ai"},
        )
        self.assertEqual(unsupported_mode.status_code, 422)

        reversed_range = await self.client.post(
            "/api/v1/analysis",
            json=self.request_body(
                start="2026-01-01T01:00:00", end="2026-01-01T00:00:00"
            ),
        )
        self.assertEqual(reversed_range.status_code, 422)

        await self.add_reading("M001", "2026-01-01T00:00:00")
        unsupported_interval = await self.client.post(
            "/api/v1/analysis",
            json={
                **self.request_body(),
                "aggregation_interval_seconds": 10**400,
            },
        )
        self.assertEqual(unsupported_interval.status_code, 422)

        too_many_meters = await self.client.post(
            "/api/v1/analysis",
            json=self.request_body(meter_ids=tuple(f"M{i:03d}" for i in range(1, 12))),
        )
        self.assertEqual(too_many_meters.status_code, 422)

        unknown = await self.client.post(
            "/api/v1/analysis",
            json=self.request_body(meter_ids=("M999",)),
        )
        self.assertEqual(unknown.status_code, 404)

        no_data = await self.client.post(
            "/api/v1/analysis",
            json=self.request_body(start="2027-01-01T00:00:00", end="2027-01-01T01:00:00"),
        )
        self.assertEqual(no_data.status_code, 200, no_data.text)
        self.assertEqual(no_data.json()["analysis_status"], "empty")
        self.assertEqual(no_data.json()["results"][0]["analysis_status"], "empty")
        self.assertEqual(no_data.json()["results"][0]["source_reading_count"], 0)

    async def test_paged_repository_change_returns_conflict_response(self):
        class ChangingRepository:
            calls = 0

            async def count(self, meter_id=None, start=None, end=None):
                self.calls += 1
                return 1 if self.calls == 1 else 0

            async def get_readings(self, **_kwargs):
                return [create_reading()]

        self.service = AnalysisService(ChangingRepository(), self.meters)
        response = await self.client.post(
            "/api/v1/analysis",
            json=self.request_body(),
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.json()["detail"]["code"], "analysis_snapshot_changed"
        )

    async def test_stable_paged_snapshot_and_oversize_rejection(self):
        await self.add_many("M001", 1500)
        readings = await self.service.get_readings(
            ("M001",), datetime(2026, 1, 1), datetime(2026, 1, 16, 15)
        )
        self.assertEqual(len(readings), 1500)
        self.assertEqual(readings[0].timestamp, datetime(2026, 1, 1))
        self.assertEqual(readings[-1].timestamp, datetime(2026, 1, 16, 14, 45))

        large_start = datetime(2026, 1, 1)
        large_count = AnalysisService.MAX_READINGS + 1
        await self.add_many("M002", large_count)
        end = large_start + timedelta(minutes=15 * large_count)
        with self.assertRaises(AnalysisTooLargeError) as error:
            await self.service.get_readings(
                ("M002",),
                large_start,
                end,
            )
        self.assertEqual(error.exception.count, large_count)
        self.assertEqual(error.exception.limit, 10_000)

        response = await self.client.post(
            "/api/v1/analysis",
            json=self.request_body(
                meter_ids=("M002",),
                start=large_start.isoformat(),
                end=end.isoformat(),
            ),
        )
        self.assertEqual(response.status_code, 413)
        self.assertEqual(
            response.json()["detail"],
            {
                "code": "analysis_reading_limit_exceeded",
                "message": "Analysis matched 10001 readings; limit is 10000",
                "max_readings": 10_000,
                "requested_readings": 10_001,
            },
        )

    async def test_limit_is_applied_across_all_selected_meters(self):
        class CountingRepository:
            async def count(self, meter_id=None, start=None, end=None):
                return 6000

            async def get_readings(self, **_kwargs):
                raise AssertionError("oversized input must be rejected before paging")

        service = AnalysisService(CountingRepository(), self.meters)
        with self.assertRaises(AnalysisTooLargeError) as error:
            await service.get_readings(
                ("M001", "M002"), datetime(2026, 1, 1), datetime(2026, 1, 2)
            )
        self.assertEqual(error.exception.count, 12_000)

    async def test_analysis_and_report_generation_run_off_loop_and_do_not_mutate_raw(self):
        reading = await self.add_reading("M001", "2026-01-01T00:00:00")

        class ThreadCheckingAdapter(BusinessLogicAdapter):
            analysis_thread = None

            def _analyze_sync(self, request):
                self.analysis_thread = threading.get_ident()
                return super()._analyze_sync(request)

        adapter = ThreadCheckingAdapter()
        self.service = AnalysisService(self.readings, self.meters, adapter=adapter)
        loop_thread = threading.get_ident()
        analysis_task = asyncio.create_task(
            self.service.analyze(
                ("M001",),
                datetime(2026, 1, 1),
                datetime(2026, 1, 1, 0, 15),
                AggregationSpec(900),
            )
        )
        await asyncio.sleep(0)
        outcome = await analysis_task
        self.assertNotEqual(adapter.analysis_thread, loop_thread)
        self.assertEqual(outcome.source_reading_count, 1)

        output = Path(self.temp_directory.name) / "analysis.pdf"
        before = await self.readings.count()
        generated = await self.service.generate_report(
            meter_ids=("M001",),
            start=datetime(2026, 1, 1),
            end=datetime(2026, 1, 1, 0, 15),
            output_path=output,
            format="pdf",
        )
        self.assertEqual(generated, str(output))
        self.assertTrue(output.is_file())
        self.assertGreater(output.stat().st_size, 0)
        self.assertEqual(await self.readings.count(), before)
        self.assertEqual(await self.readings.get_latest("M001"), reading)

    async def test_summary_cost_and_emissions_require_complete_provider_context(self):
        reading = await self.add_reading("M001", "2026-01-01T00:00:00")
        key = (reading.meter_id, reading.timestamp)
        adapter = BusinessLogicAdapter(
            tariff_provider=MappingTariffProvider(
                {key: TariffQuote("off_peak", 0.18, 0.04)}
            ),
            carbon_provider=MappingCarbonProvider(
                {key: CarbonQuote(factor_kg_co2e_per_kwh=0.2)}
            ),
        )
        service = AnalysisService(self.readings, self.meters, adapter=adapter)
        summary_service = EnergySummaryService(
            self.readings, self.meters, analysis_service=service
        )

        summary = await summary_service.get_summary(
            meter_id="M001",
            start=datetime(2026, 1, 1),
            end=datetime(2026, 1, 1, 0, 15),
        )
        self.assertIsNotNone(summary.total_cost_eur)
        self.assertIsNotNone(summary.total_emissions_kg_co2e)
        self.assertIsNone(summary.anomaly_count)

        incomplete = AnalysisService(
            self.readings,
            self.meters,
            adapter=BusinessLogicAdapter(
                tariff_provider=MappingTariffProvider({}),
                carbon_provider=MappingCarbonProvider({}),
            ),
        )
        unavailable = await EnergySummaryService(
            self.readings, self.meters, analysis_service=incomplete
        ).get_summary(
            meter_id="M001",
            start=datetime(2026, 1, 1),
            end=datetime(2026, 1, 1, 0, 15),
        )
        self.assertIsNone(unavailable.total_cost_eur)
        self.assertIsNone(unavailable.total_emissions_kg_co2e)


if __name__ == "__main__":
    unittest.main()
