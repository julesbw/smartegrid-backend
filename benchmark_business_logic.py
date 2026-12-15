
import asyncio
from time import perf_counter

import pandas as pd

from app.services.energy import calculate_energy_summary
from app.services.cost import calculate_cost_summary
from app.services.carbon import calculate_carbon_summary
from app.services.variance import compare_periods
from app.services.alerts import detect_alerts
from app.services.alert_manager import AlertManager
from app.services.validation import prepare_readings
from app.services.report_worker import ReportWorker


def measure_execution(name, function, *args, **kwargs):

    start = perf_counter()

    result = function(*args, **kwargs)

    elapsed = perf_counter() - start

    print(f"{name}: {elapsed:.6f} seconds")

    return result, elapsed


def calculate_accuracy_error(calculated, reference):

    if reference == 0:
        return 0.0 if calculated == 0 else None

    return abs(
        calculated - reference
    ) / abs(reference) * 100

def calculate_accuracy_error(calculated, reference):

    if reference == 0:
        return 0.0 if calculated == 0 else None

    return abs(calculated - reference) / abs(reference) * 100

async def main():

    df = pd.read_csv("data/energy_readings_7d.csv")

    print("\n--- SMART EGRID PERFORMANCE TEST ---\n")

    print(f"Total readings: {len(df)}")
    print(f"Total meters: {df['meter_id'].nunique()}")

    print("\n--- DATA VALIDATION ---")

    validated_data, validation_time = measure_execution(
        "Data validation",
        prepare_readings,
        data=df,
        required_columns=[
            "meter_id",
            "timestamp",
            "tariff_band"
        ],
        numeric_columns=[
            "energy_kwh",
            "power_w",
            "grid_import_kwh",
            "grid_export_kwh",
            "solar_generation_kwh",
            "battery_charge_kwh",
            "battery_discharge_kwh",
            "tariff_rate_eur_per_kwh",
            "grid_emissions_kg_co2e"
        ],
        require_validation=False
    )

    print("\n--- MATHEMATICAL SERVICES ---")

    energy, energy_time = measure_execution(
        "Energy calculations",
        calculate_energy_summary,
        validated_data
    )

    cost, cost_time = measure_execution(
        "Cost calculations",
        calculate_cost_summary,
        validated_data
    )

    carbon, carbon_time = measure_execution(
        "Carbon calculations",
        calculate_carbon_summary,
        validated_data,
        emission_factor=0.074
    )

    # Compare two days
    previous_data = validated_data[
        (validated_data["timestamp"] >= "2026-01-05") &
        (validated_data["timestamp"] < "2026-01-06")
    ]

    current_data = validated_data[
        (validated_data["timestamp"] >= "2026-01-06") &
        (validated_data["timestamp"] < "2026-01-07")
    ]

    variance, variance_time = measure_execution(
        "Period comparison",
        compare_periods,
        current_data,
        previous_data
    )

    print("\n--- ALERT PERFORMANCE ---")

    alert_data = validated_data.copy()

    alert_data["grid_cost_eur"] = (
        alert_data["grid_import_kwh"] *
        alert_data["tariff_rate_eur_per_kwh"]
    )

    thresholds = {
        "energy_kwh": 2.0,
        "power_w": 5000,
        "grid_cost_eur": 0.50,
        "grid_emissions_kg_co2e": 0.10
    }

    alerts, detection_time = measure_execution(
        "Alert detection",
        detect_alerts,
        alert_data,
        thresholds
    )

    manager = AlertManager(cooldown_minutes=30)

    processed_alerts, management_time = measure_execution(
        "Alert management",
        manager.process_alerts,
        alerts
    )

    print(f"Total detected alerts: {len(alerts)}")

    print("\n--- REPORT PERFORMANCE ---")

    worker = ReportWorker(
        output_directory="generated_reports/benchmark"
    )

    start = perf_counter()

    pdf_id = await worker.submit_report(
        data=validated_data,
        start_date="2026-01-06",
        end_date="2026-01-06",
        report_format="pdf",
        thresholds=thresholds,
        include_comparison=True
    )

    csv_id = await worker.submit_report(
        data=validated_data,
        start_date="2026-01-01",
        end_date="2026-01-07",
        report_format="csv"
    )

    results = await asyncio.gather(
        worker.wait_for_report(pdf_id),
        worker.wait_for_report(csv_id)
    )

    report_time = perf_counter() - start

    for result in results:

        print(
            f"{result['format'].upper()} report: "
            f"{result['status']}"
        )

        if result["status"] == "failed":
            print(f"Error: {result['error']}")

    print(
        f"Concurrent report generation: "
        f"{report_time:.6f} seconds"
    )

    print("\n--- PERFORMANCE SUMMARY ---")

    processing_time = (
        validation_time +
        energy_time +
        cost_time +
        carbon_time +
        variance_time
    )

    alert_time = detection_time + management_time

    print(
        f"Data processing: "
        f"{processing_time:.6f} seconds"
    )

    print(
        f"Alert processing: "
        f"{alert_time:.6f} seconds"
    )

    print(
        f"Report generation: "
        f"{report_time:.6f} seconds"
    )

    print("\n--- LOCAL PERFORMANCE CHECK ---")

    print(
        "Data processing:",
        "PASS" if processing_time < 10 else "FAIL"
    )

    print(
        "Alert processing:",
        "PASS" if alert_time < 15 else "FAIL"
    )

    print(
        "Report generation:",
        "PASS" if all(
            r["status"] == "completed" for r in results
        ) else "FAIL"
    )


    print("\n--- ACCURACY TEST ---")

    reference_cost = float(
        validated_data["estimated_cost_eur"].sum()
    )

    reference_carbon = float(
        validated_data["grid_emissions_kg_co2e"].sum()
    )

    cost_error = calculate_accuracy_error(
        cost["theoretical_cost_eur"],
        reference_cost
    )

    carbon_error = calculate_accuracy_error(
        carbon["carbon_emissions_kg_co2e"],
        reference_carbon
    )

    print(f"Reference cost: {reference_cost:.6f} EUR")

    print(
        f"Calculated cost: "
        f"{cost['theoretical_cost_eur']:.6f} EUR"
    )

    print(f"Cost error: {cost_error:.6f}%")

    print(
        f"Reference carbon: "
        f"{reference_carbon:.6f} kg CO2e"
    )

    print(
        f"Calculated carbon: "
        f"{carbon['carbon_emissions_kg_co2e']:.6f} kg CO2e"
    )

    print(f"Carbon error: {carbon_error:.6f}%")

    print("\n--- ACCURACY CHECK ---")

    print(
        "Cost accuracy:",
        "PASS" if cost_error <= 5 else "FAIL"
    )

    print(
        "Carbon accuracy:",
        "PASS" if carbon_error <= 5 else "FAIL"
    )


if __name__ == "__main__":
    asyncio.run(main())

