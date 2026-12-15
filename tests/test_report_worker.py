
import asyncio
from pathlib import Path
from uuid import UUID

import pandas as pd
import pytest

from app.services.report_worker import ReportWorker


@pytest.fixture
def sample_data():

    return pd.DataFrame({
        "timestamp": [
            "2026-01-01T10:00:00Z",
            "2026-01-01T10:15:00Z",
            "2026-01-02T10:00:00Z",
            "2026-01-02T10:15:00Z"
        ],
        "meter_id": [
            "M001", "M002", "M001", "M002"
        ],
        "energy_kwh": [10, 20, 15, 25],
        "solar_generation_kwh": [2, 4, 3, 5],
        "grid_import_kwh": [8, 16, 12, 20],
        "grid_export_kwh": [0, 0, 0, 0],
        "battery_charge_kwh": [0, 0, 0, 0],
        "battery_discharge_kwh": [0, 0, 0, 0],
        "power_w": [40000, 80000, 60000, 100000],
        "tariff_band": ["peak"] * 4,
        "tariff_rate_eur_per_kwh": [0.25] * 4,
        "grid_emissions_kg_co2e": [
            0.592, 1.184, 0.888, 1.480
        ],
        "is_valid": [True] * 4
    })


def test_invalid_concurrency(tmp_path):

    with pytest.raises(ValueError):

        ReportWorker(
            output_directory=str(tmp_path),
            max_concurrent=0
        )


def test_submit_report(sample_data, tmp_path):

    async def run():

        worker = ReportWorker(str(tmp_path))

        report_id = await worker.submit_report(
            sample_data,
            "2026-01-01",
            "2026-01-02",
            report_format="csv"
        )

        assert str(UUID(report_id)) == report_id

        result = await worker.wait_for_report(report_id)

        assert result["status"] == "completed"

    asyncio.run(run())


def test_initial_status(sample_data, tmp_path):

    async def run():

        worker = ReportWorker(str(tmp_path))

        report_id = await worker.submit_report(
            sample_data,
            "2026-01-01",
            "2026-01-02",
            report_format="csv"
        )

        status = worker.get_report_status(report_id)

        assert status["status"] == "pending"

        await worker.wait_for_report(report_id)

    asyncio.run(run())


def test_async_csv_generation(sample_data, tmp_path):

    async def run():

        worker = ReportWorker(str(tmp_path))

        report_id = await worker.submit_report(
            sample_data,
            "2026-01-01",
            "2026-01-02",
            report_format="csv"
        )

        result = await worker.wait_for_report(report_id)

        assert result["status"] == "completed"

        path = Path(result["file_path"])

        assert path.exists()
        assert path.suffix == ".csv"

        content = pd.read_csv(path)

        assert len(content) == 4

    asyncio.run(run())


def test_async_pdf_generation(sample_data, tmp_path):

    async def run():

        worker = ReportWorker(str(tmp_path))

        report_id = await worker.submit_report(
            sample_data,
            "2026-01-01",
            "2026-01-02",
            report_format="pdf"
        )

        result = await worker.wait_for_report(report_id)

        assert result["status"] == "completed"

        path = Path(result["file_path"])

        assert path.exists()
        assert path.read_bytes().startswith(b"%PDF-")

    asyncio.run(run())


def test_concurrent_reports(sample_data, tmp_path):

    async def run():

        worker = ReportWorker(
            str(tmp_path),
            max_concurrent=2
        )

        pdf_id = await worker.submit_report(
            sample_data,
            "2026-01-02",
            "2026-01-02",
            report_format="pdf",
            include_comparison=True
        )

        csv_id = await worker.submit_report(
            sample_data,
            "2026-01-01",
            "2026-01-02",
            report_format="csv"
        )

        results = await asyncio.gather(
            worker.wait_for_report(pdf_id),
            worker.wait_for_report(csv_id)
        )

        assert pdf_id != csv_id

        assert all(
            result["status"] == "completed"
            for result in results
        )

        assert results[0]["file_path"] != (
            results[1]["file_path"]
        )

    asyncio.run(run())


def test_concurrency_limit(sample_data, tmp_path):

    async def run():

        worker = ReportWorker(
            str(tmp_path),
            max_concurrent=1
        )

        # Occupy the only available worker slot
        await worker.semaphore.acquire()

        try:

            report_id = await worker.submit_report(
                sample_data,
                "2026-01-01",
                "2026-01-02",
                report_format="csv"
            )

            await asyncio.sleep(0)

            result = worker.get_report_status(report_id)

            assert result["status"] == "pending"

        finally:

            worker.semaphore.release()

        result = await worker.wait_for_report(report_id)

        assert result["status"] == "completed"

    asyncio.run(run())


def test_failed_report(sample_data, tmp_path):

    async def run():

        worker = ReportWorker(str(tmp_path))

        report_id = await worker.submit_report(
            sample_data,
            "2026-02-01",
            "2026-02-02",
            report_format="pdf"
        )

        result = await worker.wait_for_report(report_id)

        assert result["status"] == "failed"
        assert result["error"] is not None
        assert result["file_path"] is None
        assert result["completed_at"] is not None

    asyncio.run(run())


def test_invalid_format(sample_data, tmp_path):

    async def run():

        worker = ReportWorker(str(tmp_path))

        with pytest.raises(ValueError):

            await worker.submit_report(
                sample_data,
                "2026-01-01",
                "2026-01-02",
                report_format="xlsx"
            )

    asyncio.run(run())


def test_csv_comparison_not_supported(
    sample_data,
    tmp_path
):

    async def run():

        worker = ReportWorker(str(tmp_path))

        with pytest.raises(ValueError):

            await worker.submit_report(
                sample_data,
                "2026-01-02",
                "2026-01-02",
                report_format="csv",
                include_comparison=True
            )

    asyncio.run(run())


def test_unknown_report(tmp_path):

    worker = ReportWorker(str(tmp_path))

    with pytest.raises(KeyError):

        worker.get_report_status("unknown-id")


def test_report_metadata(sample_data, tmp_path):

    async def run():

        worker = ReportWorker(str(tmp_path))

        report_id = await worker.submit_report(
            sample_data,
            "2026-01-01",
            "2026-01-02",
            report_format="csv",
            meter_id="M001"
        )

        result = await worker.wait_for_report(report_id)

        assert result["report_id"] == report_id
        assert result["format"] == "csv"
        assert result["meter_id"] == "M001"
        assert result["start_date"] == "2026-01-01"
        assert result["end_date"] == "2026-01-02"
        assert result["created_at"] is not None
        assert result["completed_at"] is not None
        assert result["error"] is None

    asyncio.run(run())


def test_list_reports(sample_data, tmp_path):

    async def run():

        worker = ReportWorker(str(tmp_path))

        ids = []

        for _ in range(3):

            report_id = await worker.submit_report(
                sample_data,
                "2026-01-01",
                "2026-01-02",
                report_format="csv"
            )

            ids.append(report_id)

        await asyncio.gather(
            *[
                worker.wait_for_report(report_id)
                for report_id in ids
            ]
        )

        reports = worker.list_reports()

        assert len(reports) == 3

        assert len(set(ids)) == 3

        assert all(
            report["status"] == "completed"
            for report in reports
        )

    asyncio.run(run())
