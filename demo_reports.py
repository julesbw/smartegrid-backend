
import pandas as pd
import json

from app.services.reports import (
    generate_report_summary,
    generate_csv_report
)


df = pd.read_csv("data/energy_readings_7d.csv")


# Generate report summary
summary = generate_report_summary(
    data=df,
    start_date="2026-01-01",
    end_date="2026-01-07",
    meter_id=None
)

print("\n--- SMART EGRID REPORT SUMMARY ---\n")

print(
    json.dumps(
        summary,
        indent=4
    )
)


# Generate CSV report
csv_path = generate_csv_report(
    data=df,
    start_date="2026-01-01",
    end_date="2026-01-07",
    output_path="generated_reports/energy_report.csv",
    meter_id=None
)

print("\n--- CSV REPORT GENERATED ---")

print(f"File: {csv_path}")


individual_report = generate_csv_report(
    data=df,
    start_date="2026-01-01",
    end_date="2026-01-07",
    output_path="generated_reports/M001_report.csv",
    meter_id="M001"
)

print(f"\nIndividual report: {individual_report}")


from app.services.reports import generate_pdf_report


thresholds = {
    "energy_kwh": 2.0,
    "power_w": 5000,
    "grid_cost_eur": 0.50,
    "grid_emissions_kg_co2e": 0.10
}


pdf_path = generate_pdf_report(
    data=df,
    start_date="2026-01-01",
    end_date="2026-01-07",
    output_path="generated_reports/energy_report.pdf",
    meter_id=None,
    emission_factor=0.074,
    thresholds=thresholds
)


print("\n--- PDF REPORT GENERATED ---")

print(f"File: {pdf_path}")


individual_pdf = generate_pdf_report(
    data=df,
    start_date="2026-01-01",
    end_date="2026-01-07",
    output_path="generated_reports/M001_report.pdf",
    meter_id="M001",
    thresholds=thresholds
)

print(f"\nIndividual PDF: {individual_pdf}")


comparison_pdf = generate_pdf_report(
    data=df,
    start_date="2026-01-06",
    end_date="2026-01-06",
    output_path="generated_reports/comparison_report.pdf",
    meter_id=None,
    emission_factor=0.074,
    thresholds=thresholds,
    include_comparison=True
)

print("\n--- COMPARISON PDF GENERATED ---")

print(f"File: {comparison_pdf}")


custom_pdf = generate_pdf_report(
    data=df,
    start_date="2026-01-04",
    end_date="2026-01-06",
    output_path="generated_reports/custom_comparison.pdf",
    meter_id=None,
    thresholds=thresholds,
    include_comparison=True,
    previous_start_date="2026-01-01",
    previous_end_date="2026-01-03"
)

print(f"\nCustom comparison: {custom_pdf}")
