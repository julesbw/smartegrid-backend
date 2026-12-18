
import asyncio
import json

import pandas as pd

from app.services.report_worker import ReportWorker


async def main():

    df = pd.read_csv(
        "data/energy_readings_7d.csv"
    )

    worker = ReportWorker()

    thresholds = {
        "energy_kwh": 2.0,
        "power_w": 5000,
        "grid_cost_eur": 0.50,
        "grid_emissions_kg_co2e": 0.10
    }

    # Request a PDF report
    pdf_id = await worker.submit_report(
        data=df,
        start_date="2026-01-06",
        end_date="2026-01-06",
        report_format="pdf",
        thresholds=thresholds,
        include_comparison=True
    )

    # Request a CSV report
    csv_id = await worker.submit_report(
        data=df,
        start_date="2026-01-01",
        end_date="2026-01-07",
        report_format="csv",
        meter_id="M001"
    )

    print("\n--- REPORT REQUESTS ---")

    print(f"PDF report ID: {pdf_id}")
    print(f"CSV report ID: {csv_id}")

    print("\n--- INITIAL STATUS ---")

    print(worker.get_report_status(pdf_id))
    print(worker.get_report_status(csv_id))

    # Monitor both reports
    while True:

        pdf_status = worker.get_report_status(pdf_id)
        csv_status = worker.get_report_status(csv_id)

        print(
            f"PDF: {pdf_status['status']} | "
            f"CSV: {csv_status['status']}"
        )

        finished = ["completed", "failed"]

        if (
            pdf_status["status"] in finished
            and csv_status["status"] in finished
        ):
            break

        await asyncio.sleep(0.1)

    print("\n--- FINAL REPORT METADATA ---")

    print(
        json.dumps(
            worker.list_reports(),
            indent=4
        )
    )


if __name__ == "__main__":

    asyncio.run(main())
