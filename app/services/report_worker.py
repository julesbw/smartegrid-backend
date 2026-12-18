
import asyncio
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pandas as pd

from app.services.reports import (
    generate_csv_report,
    generate_pdf_report
)


class ReportWorker:

    def __init__(
        self,
        output_directory: str = "generated_reports",
        max_concurrent: int = 2
    ):

        if type(max_concurrent) is not int or max_concurrent < 1:
            raise ValueError("Invalid concurrency limit")

        self.output_directory = Path(output_directory)

        self.output_directory.mkdir(
            parents=True,
            exist_ok=True
        )

        self.jobs = {}
        self.tasks = {}

        self.semaphore = asyncio.Semaphore(
            max_concurrent
        )


    async def submit_report(
        self,
        data: pd.DataFrame,
        start_date: str,
        end_date: str,
        report_format: str = "pdf",
        meter_id: str | None = None,
        emission_factor: float = 0.074,
        thresholds: dict | None = None,
        include_comparison: bool = False,
        previous_start_date: str | None = None,
        previous_end_date: str | None = None
    ) -> str:

        report_format = report_format.lower()

        if report_format not in ["pdf", "csv"]:
            raise ValueError("Unsupported report format")

        if report_format == "csv" and include_comparison:
            raise ValueError(
                "Period comparison is only supported in PDF"
            )

        report_id = str(uuid4())

        output_path = self.output_directory / (
            f"{report_id}.{report_format}"
        )

        self.jobs[report_id] = {
            "report_id": report_id,
            "status": "pending",
            "format": report_format,
            "meter_id": meter_id,
            "start_date": start_date,
            "end_date": end_date,
            "created_at": datetime.now(
                timezone.utc
            ).isoformat(),
            "completed_at": None,
            "file_path": None,
            "error": None
        }

        task = asyncio.create_task(
            self._process_report(
                report_id=report_id,
                data=data.copy(deep=True),
                start_date=start_date,
                end_date=end_date,
                report_format=report_format,
                output_path=str(output_path),
                meter_id=meter_id,
                emission_factor=emission_factor,
                thresholds=(
                    thresholds.copy()
                    if thresholds is not None
                    else None
                ),
                include_comparison=include_comparison,
                previous_start_date=previous_start_date,
                previous_end_date=previous_end_date
            )
        )

        self.tasks[report_id] = task

        return report_id


    async def _process_report(
        self,
        report_id: str,
        data: pd.DataFrame,
        start_date: str,
        end_date: str,
        report_format: str,
        output_path: str,
        meter_id: str | None,
        emission_factor: float,
        thresholds: dict | None,
        include_comparison: bool,
        previous_start_date: str | None,
        previous_end_date: str | None
    ):

        job = self.jobs[report_id]

        async with self.semaphore:

            job["status"] = "processing"

            try:

                if report_format == "csv":

                    file_path = await asyncio.to_thread(
                        generate_csv_report,
                        data=data,
                        start_date=start_date,
                        end_date=end_date,
                        output_path=output_path,
                        meter_id=meter_id
                    )

                else:

                    file_path = await asyncio.to_thread(
                        generate_pdf_report,
                        data=data,
                        start_date=start_date,
                        end_date=end_date,
                        output_path=output_path,
                        meter_id=meter_id,
                        emission_factor=emission_factor,
                        thresholds=thresholds,
                        include_comparison=include_comparison,
                        previous_start_date=previous_start_date,
                        previous_end_date=previous_end_date
                    )

                job["file_path"] = file_path
                job["status"] = "completed"

            except Exception as error:

                job["status"] = "failed"
                job["error"] = str(error)

            finally:

                job["completed_at"] = datetime.now(
                    timezone.utc
                ).isoformat()


    def get_report_status(
        self,
        report_id: str
    ) -> dict:

        if report_id not in self.jobs:
            raise KeyError("Report not found")

        return self.jobs[report_id].copy()


    def list_reports(self) -> list:

        return [
            job.copy()
            for job in self.jobs.values()
        ]


    async def wait_for_report(
        self,
        report_id: str
    ) -> dict:

        if report_id not in self.tasks:
            raise KeyError("Report not found")

        await asyncio.shield(
            self.tasks[report_id]
        )

        return self.get_report_status(report_id)
