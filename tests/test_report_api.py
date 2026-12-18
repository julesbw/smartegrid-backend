"""Persistent integration tests for report downloads."""

import csv
import io
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI

from app.api.dependencies import get_analysis_service
from app.api.v1.endpoints.reports import router as reports_router
from app.core.config import BUILDING_METADATA_PATH
from app.db.engine import create_database
from app.db.metadata import initialize_meter_metadata
from app.repositories.sqlalchemy_meter_repository import SQLAlchemyMeterRepository
from app.repositories.sqlalchemy_telemetry_repository import (
    SQLAlchemyTelemetryRepository,
)
from app.services.analysis_service import AnalysisService, AnalysisTooLargeError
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


class TestPersistentReportAPI(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp_directory = tempfile.TemporaryDirectory(
            prefix="smartegrid-report-api-"
        )
        database_path = Path(self.temp_directory.name) / "reports.db"
        database_url = f"sqlite+aiosqlite:///{database_path}"
        run_migration(database_url)
        self.database = create_database(database_url)
        await initialize_meter_metadata(
            self.database.sessions,
            BUILDING_METADATA_PATH,
        )
        self.meters = SQLAlchemyMeterRepository(self.database.sessions)
        self.readings = SQLAlchemyTelemetryRepository(self.database.sessions)
        self.service = AnalysisService(self.readings, self.meters)

        self.app = FastAPI()
        self.app.include_router(reports_router, prefix="/api/v1")
        self.app.dependency_overrides[get_analysis_service] = lambda: self.service
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app),
            base_url="http://test",
        )

    async def asyncTearDown(self):
        await self.client.aclose()
        await self.database.dispose()
        self.temp_directory.cleanup()

    async def add_reading(self, timestamp: str):
        reading = create_reading(meter_id="M001", timestamp=timestamp)
        self.assertTrue(await self.readings.save(reading))
        return reading

    @staticmethod
    def request_body(**overrides):
        return {
            "meter_ids": ["M001"],
            "start": "2026-01-01T00:00:00",
            "end": "2026-01-01T00:15:00",
            "format": "pdf",
            **overrides,
        }

    async def test_pdf_download_is_bounded_and_read_only(self):
        await self.add_reading("2026-01-01T00:00:00")
        latest = await self.add_reading("2026-01-01T00:15:00")
        before = await self.readings.count()
        loop_thread = threading.get_ident()
        render_threads = []

        from app.analytics.business.reports import generate_pdf_report

        def thread_check(*args, **kwargs):
            render_threads.append(threading.get_ident())
            return generate_pdf_report(*args, **kwargs)

        with patch(
            "app.analytics.business.reports.generate_pdf_report",
            side_effect=thread_check,
        ):
            response = await self.client.post(
                "/api/v1/reports",
                json=self.request_body(),
            )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["content-type"], "application/pdf")
        self.assertIn(
            "attachment; filename=\"smartegrid-report_",
            response.headers["content-disposition"],
        )
        self.assertTrue(response.content.startswith(b"%PDF-"))
        self.assertGreater(len(response.content), 100)
        self.assertTrue(render_threads)
        self.assertNotEqual(render_threads[0], loop_thread)
        self.assertEqual(await self.readings.count(), before)
        self.assertEqual(await self.readings.get_latest("M001"), latest)

    async def test_csv_download_uses_half_open_range_and_keeps_context_null(self):
        await self.add_reading("2026-01-01T00:00:00")
        await self.add_reading("2026-01-01T00:15:00")

        response = await self.client.post(
            "/api/v1/reports",
            json=self.request_body(format="csv"),
        )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.headers["content-type"].startswith("text/csv"))
        self.assertTrue(response.headers["content-disposition"].endswith(".csv\""))
        records = list(csv.DictReader(io.StringIO(response.text)))
        self.assertEqual(len(records), 1)
        self.assertEqual(
            datetime.fromisoformat(records[0]["timestamp"]),
            datetime(2026, 1, 1),
        )
        self.assertEqual(records[0]["grid_cost_eur"], "")
        self.assertEqual(records[0]["carbon_emissions_kg_co2e"], "")

    async def test_request_validation_and_unknown_meter_errors(self):
        duplicate = await self.client.post(
            "/api/v1/reports",
            json=self.request_body(meter_ids=["M001", "M001"]),
        )
        self.assertEqual(duplicate.status_code, 422)

        invalid_range = await self.client.post(
            "/api/v1/reports",
            json=self.request_body(
                start="2026-01-01T00:15:00",
                end="2026-01-01T00:00:00",
            ),
        )
        self.assertEqual(invalid_range.status_code, 422)

        unknown = await self.client.post(
            "/api/v1/reports",
            json=self.request_body(meter_ids=["M999"]),
        )
        self.assertEqual(unknown.status_code, 404)

        arbitrary_path = await self.client.post(
            "/api/v1/reports",
            json=self.request_body(output_path="/tmp/should-not-be-created.pdf"),
        )
        self.assertEqual(arbitrary_path.status_code, 422)
        self.assertFalse(Path("/tmp/should-not-be-created.pdf").exists())

    async def test_empty_and_oversized_requests_have_explicit_errors(self):
        empty = await self.client.post(
            "/api/v1/reports",
            json=self.request_body(),
        )
        self.assertEqual(empty.status_code, 422)
        self.assertIn("No readings", empty.json()["detail"])

        self.service.get_readings = AsyncMock(
            side_effect=AnalysisTooLargeError(10_001, 10_000)
        )
        oversized = await self.client.post(
            "/api/v1/reports",
            json=self.request_body(),
        )
        self.assertEqual(oversized.status_code, 413)
        self.assertEqual(
            oversized.json()["detail"],
            {
                "code": "analysis_reading_limit_exceeded",
                "message": "Analysis matched 10001 readings; limit is 10000",
                "max_readings": 10_000,
                "requested_readings": 10_001,
            },
        )

    async def test_download_filename_header_is_exposed_to_browser_clients(self):
        from app.main import app as runtime_app

        cors = next(
            middleware
            for middleware in runtime_app.user_middleware
            if middleware.cls.__name__ == "CORSMiddleware"
        )
        self.assertIn("Content-Disposition", cors.kwargs["expose_headers"])


if __name__ == "__main__":
    unittest.main()
