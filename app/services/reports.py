from app.services.variance import compare_periods
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.styles import ParagraphStyle

from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle
)

from reportlab.graphics.shapes import Drawing
from reportlab.graphics.charts.barcharts import (
    HorizontalBarChart
)

from app.services.alerts import (
    detect_alerts,
    calculate_alert_summary
)



from pathlib import Path
import pandas as pd
from app.services.validation import validate_numeric_columns, validate_required_columns

from app.services.energy import (
    get_valid_readings,
    calculate_energy_summary
)

from app.services.cost import calculate_cost_summary

from app.services.carbon import (
    calculate_carbon_summary,
    calculate_reference_emissions
)


def filter_report_data(
    data: pd.DataFrame,
    start_date: str,
    end_date: str,
    meter_id: str | None = None
) -> pd.DataFrame:

    filtered_data = get_valid_readings(data).copy()

    validate_required_columns(filtered_data, ["meter_id", "timestamp"])
    filtered_data["timestamp"] = pd.to_datetime(
        filtered_data["timestamp"],
        utc=True
    )

    start = pd.to_datetime(start_date, utc=True)
    end = pd.to_datetime(end_date, utc=True)

    if pd.isna(start) or pd.isna(end):
        raise ValueError("Invalid report dates")

    if start > end:
        raise ValueError("Invalid date range")

    # Include the entire final day
    end_exclusive = end + pd.Timedelta(days=1)

    filtered_data = filtered_data[
        (filtered_data["timestamp"] >= start) &
        (filtered_data["timestamp"] < end_exclusive)
    ]

    # Filter by meter if requested
    if meter_id is not None:

        filtered_data = filtered_data[
            filtered_data["meter_id"] == meter_id
        ]

    if filtered_data.empty:
        raise ValueError(
            "No valid readings found for the selected period"
        )

    return filtered_data.sort_values(
        ["timestamp", "meter_id"]
    )


def generate_report_summary(
    data: pd.DataFrame,
    start_date: str,
    end_date: str,
    meter_id: str | None = None,
    emission_factor: float = 0.074
) -> dict:

    filtered_data = filter_report_data(
        data,
        start_date,
        end_date,
        meter_id
    )

    energy_summary = calculate_energy_summary(
        filtered_data
    )

    cost_summary = calculate_cost_summary(
        filtered_data
    )

    carbon_summary = calculate_carbon_summary(
        filtered_data,
        emission_factor
    )

    if "grid_emissions_kg_co2e" in filtered_data.columns:

        carbon_summary["reference_emissions_kg_co2e"] = (
            calculate_reference_emissions(filtered_data)
        )

    return {
        "metadata": {
            "meter_id": meter_id,
            "start_date": start_date,
            "end_date": end_date,
            "total_readings": len(filtered_data),
            "total_meters": int(
                filtered_data["meter_id"].nunique()
            )
        },
        "energy": energy_summary,
        "cost": cost_summary,
        "carbon": carbon_summary
    }


def generate_csv_report(
    data: pd.DataFrame,
    start_date: str,
    end_date: str,
    output_path: str,
    meter_id: str | None = None
) -> str:

    filtered_data = filter_report_data(
        data,
        start_date,
        end_date,
        meter_id
    )

    validate_numeric_columns(filtered_data, ["grid_import_kwh", "energy_kwh", "tariff_rate_eur_per_kwh"])
    filtered_data["grid_cost_eur"] = (
        filtered_data["grid_import_kwh"] *
        filtered_data["tariff_rate_eur_per_kwh"]
    )

    filtered_data["energy_savings_eur"] = (
        filtered_data["energy_kwh"] *
        filtered_data["tariff_rate_eur_per_kwh"] -
        filtered_data["grid_cost_eur"]
    )

    path = Path(output_path)

    if path.suffix.lower() != ".csv":
        raise ValueError("Output file must be a CSV")

    path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    filtered_data.to_csv(
        path,
        index=False
    )

    return str(path)


def create_report_table(rows: list) -> Table:

    table = Table(
        rows,
        colWidths=[310, 170],
        repeatRows=1
    )

    table.setStyle(TableStyle([

        (
            "BACKGROUND", (0, 0), (-1, 0),
            colors.HexColor("#153C48")
        ),

        (
            "TEXTCOLOR", (0, 0), (-1, 0),
            colors.white
        ),

        (
            "FONTNAME", (0, 0), (-1, 0),
            "Helvetica-Bold"
        ),

        (
            "FONTNAME", (0, 1), (-1, -1),
            "Helvetica"
        ),

        (
            "FONTSIZE", (0, 0), (-1, -1),
            10
        ),

        (
            "ALIGN", (1, 1), (-1, -1),
            "RIGHT"
        ),

        (
            "ROWBACKGROUNDS", (0, 1), (-1, -1),
            [
                colors.HexColor("#F0F6F5"),
                colors.white
            ]
        ),

        (
            "BOTTOMPADDING", (0, 0), (-1, -1),
            8
        ),

        (
            "TOPPADDING", (0, 0), (-1, -1),
            8
        )
    ]))

    return table


def create_energy_chart(energy: dict) -> Drawing:

    drawing = Drawing(480, 190)

    chart = HorizontalBarChart()

    chart.x = 125
    chart.y = 25

    chart.height = 145
    chart.width = 315

    chart.data = [[
        energy["total_energy_kwh"],
        energy["solar_generation_kwh"],
        energy["grid_import_kwh"],
        energy["grid_export_kwh"]
    ]]

    chart.categoryAxis.categoryNames = [
        "Consumption",
        "Solar generation",
        "Grid import",
        "Grid export"
    ]

    chart.categoryAxis.labels.fontSize = 9

    chart.valueAxis.valueMin = 0

    chart.bars[0].fillColor = (
        colors.HexColor("#167D69")
    )

    chart.barWidth = 18

    drawing.add(chart)

    return drawing


def generate_pdf_report(
    data: pd.DataFrame,
    start_date: str,
    end_date: str,
    output_path: str,
    meter_id: str | None = None,
    emission_factor: float = 0.074,
    thresholds: dict | None = None,
    include_comparison: bool = False,
    previous_start_date: str | None = None,
    previous_end_date: str | None = None
    
) -> str:

    # Generate report indicators
    summary = generate_report_summary(
        data,
        start_date,
        end_date,
        meter_id,
        emission_factor
    )

    metadata = summary["metadata"]
    energy = summary["energy"]
    cost = summary["cost"]
    carbon = summary["carbon"]

    # Prepare output file
    path = Path(output_path)

    if path.suffix.lower() != ".pdf":
        raise ValueError("Output file must be a PDF")

    path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    document = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        rightMargin=45,
        leftMargin=45,
        topMargin=40,
        bottomMargin=40,
        title="SmartEGrid Energy Performance Report"
    )

    styles = getSampleStyleSheet()

    styles.add(ParagraphStyle(
        name="ReportTitle",
        fontSize=26,
        leading=30,
        textColor=colors.HexColor("#153C48"),
        spaceAfter=12
    ))

    styles.add(ParagraphStyle(
        name="SectionTitle",
        fontSize=15,
        leading=18,
        textColor=colors.HexColor("#167D69"),
        spaceBefore=15,
        spaceAfter=10
    ))

    elements = []

    # Report header
    elements.append(
        Paragraph("SmartEGrid", styles["ReportTitle"])
    )

    elements.append(
        Paragraph(
            "ENERGY PERFORMANCE REPORT",
            styles["Heading2"]
        )
    )

    scope = meter_id if meter_id else "All meters"

    elements.append(
        Paragraph(
            f"Period: {start_date} to {end_date}",
            styles["Normal"]
        )
    )

    elements.append(
        Paragraph(
            f"Scope: {scope}",
            styles["Normal"]
        )
    )

    elements.append(
        Paragraph(
            f"Total readings: "
            f"{metadata['total_readings']:,}",
            styles["Normal"]
        )
    )

    elements.append(
        Paragraph(
            f"Total meters: {metadata['total_meters']}",
            styles["Normal"]
        )
    )

    elements.append(Spacer(1, 15))

    # Section 1: Executive summary
    elements.append(
        Paragraph(
            "01. Executive Summary",
            styles["SectionTitle"]
        )
    )

    executive_rows = [
        ["Indicator", "Result"],

        [
            "Total energy consumption",
            f"{energy['total_energy_kwh']:,.2f} kWh"
        ],

        [
            "Grid electricity cost",
            f"{cost['total_cost_eur']:,.2f} EUR"
        ],

        [
            "Estimated energy savings",
            f"{cost['energy_savings_eur']:,.2f} EUR"
        ],

        [
            "Estimated carbon emissions",
            f"{carbon['carbon_emissions_kg_co2e']:,.2f} kg CO2e"
        ]
    ]

    elements.append(
        create_report_table(executive_rows)
    )

    # Section 2: Energy performance
    elements.append(
        Paragraph(
            "02. Energy Performance",
            styles["SectionTitle"]
        )
    )

    energy_rows = [["Energy metric", "Value (kWh)"]]

    energy_labels = {
        "total_energy_kwh": "Total consumption",
        "solar_generation_kwh": "Solar generation",
        "grid_import_kwh": "Grid import",
        "grid_export_kwh": "Grid export",
        "battery_charge_kwh": "Battery charge",
        "battery_discharge_kwh": "Battery discharge",
        "net_grid_energy_kwh": "Net grid energy"
    }

    for key, label in energy_labels.items():

        energy_rows.append([
            label,
            f"{energy[key]:,.2f}"
        ])

    elements.append(
        create_report_table(energy_rows)
    )

    elements.append(Spacer(1, 12))

    elements.append(
        create_energy_chart(energy)
    )

    # Section 3: Financial performance
    elements.append(
        Paragraph(
            "03. Financial Performance",
            styles["SectionTitle"]
        )
    )

    cost_rows = [
        ["Financial metric", "Value"],

        [
            "Peak electricity cost",
            f"{cost['peak_cost_eur']:,.2f} EUR"
        ],

        [
            "Off-peak electricity cost",
            f"{cost['off_peak_cost_eur']:,.2f} EUR"
        ],

        [
            "Weekend electricity cost",
            f"{cost['weekend_cost_eur']:,.2f} EUR"
        ],

        [
            "Theoretical energy cost",
            f"{cost['theoretical_cost_eur']:,.2f} EUR"
        ],

        [
            "Grid electricity cost",
            f"{cost['total_cost_eur']:,.2f} EUR"
        ],

        [
            "Estimated energy savings",
            f"{cost['energy_savings_eur']:,.2f} EUR"
        ],

        [
            "Cost reduction",
            f"{cost['savings_percentage']:.2f}%"
        ],

        [
            "Export revenue",
            f"{cost['export_revenue_eur']:,.2f} EUR"
        ],

        [
            "Net electricity cost",
            f"{cost['net_cost_eur']:,.2f} EUR"
        ]
    ]

    elements.append(
        create_report_table(cost_rows)
    )

    # Section 4: Environmental impact
    elements.append(
        Paragraph(
            "04. Environmental Impact",
            styles["SectionTitle"]
        )
    )

    carbon_rows = [
        ["Environmental metric", "Value"],

        [
            "Grid energy imported",
            f"{carbon['grid_import_kwh']:,.2f} kWh"
        ],

        [
            "Emission factor",
            f"{emission_factor:.4f} kg CO2e/kWh"
        ],

        [
            "Estimated carbon emissions",
            f"{carbon['carbon_emissions_kg_co2e']:,.2f} kg CO2e"
        ],

        [
            "Carbon emissions in tonnes",
            f"{carbon['carbon_emissions_tonnes_co2e']:.4f} t CO2e"
        ]
    ]

    if "reference_emissions_kg_co2e" in carbon:

        carbon_rows.append([
            "Reference emissions",
            f"{carbon['reference_emissions_kg_co2e']:,.2f} kg CO2e"
        ])

    elements.append(
        create_report_table(carbon_rows)
    )

    # Section 5: Threshold alerts
    elements.append(
        Paragraph(
            "05. Threshold Alerts",
            styles["SectionTitle"]
        )
    )

    if thresholds is not None:

        alert_data = filter_report_data(
            data,
            start_date,
            end_date,
            meter_id
        ).copy()

        alert_data["grid_cost_eur"] = (
            alert_data["grid_import_kwh"] *
            alert_data["tariff_rate_eur_per_kwh"]
        )

        alerts = detect_alerts(
            alert_data,
            thresholds
        )

        alert_summary = calculate_alert_summary(
            alerts
        )

        alert_rows = [
            ["Alert metric", "Count"],

            [
                "Total alerts",
                str(alert_summary["total_alerts"])
            ],

            [
                "Low severity",
                str(alert_summary["low_severity"])
            ],

            [
                "Medium severity",
                str(alert_summary["medium_severity"])
            ],

            [
                "High severity",
                str(alert_summary["high_severity"])
            ]
        ]

        elements.append(
            create_report_table(alert_rows)
        )

        elements.append(Spacer(1, 8))

        elements.append(
            Paragraph(
                "Alert counts represent threshold breaches "
                "detected in historical readings.",
                styles["Normal"]
            )
        )

    else:

        elements.append(
            Paragraph(
                "Threshold alerts were not evaluated.",
                styles["Normal"]
            )
        )

    # Section 6: Period comparison
    if include_comparison:

        comparison = generate_comparison_summary(
            data=data,
            start_date=start_date,
            end_date=end_date,
            meter_id=meter_id,
            emission_factor=emission_factor,
            previous_start_date=previous_start_date,
            previous_end_date=previous_end_date
        )

        previous = comparison["previous_period"]
        current = comparison["current_period"]

        elements.append(
            Paragraph(
                "06. Period Comparison",
                styles["SectionTitle"]
            )
        )

        elements.append(
            Paragraph(
                f"Previous period: "
                f"{previous['start_date']} to "
                f"{previous['end_date']}",
                styles["Normal"]
            )
        )

        elements.append(
            Paragraph(
                f"Current period: "
                f"{current['start_date']} to "
                f"{current['end_date']}",
                styles["Normal"]
            )
        )

        elements.append(Spacer(1, 10))

        elements.append(
            create_comparison_table(comparison)
        )

        elements.append(Spacer(1, 8))

        elements.append(
            Paragraph(
                "Percentage changes are calculated relative "
                "to the previous period. N/A indicates an "
                "undefined percentage change.",
                styles["Normal"]
            )
        )

        if (
            current["total_readings"] !=
            previous["total_readings"]
        ):
            elements.append(
                Paragraph(
                    "Warning: The periods contain different "
                    "numbers of readings. Comparisons may "
                    "be affected by incomplete data.",
                    styles["Normal"]
                )
            )

    # Report methodology
    elements.append(
        Paragraph(
            "Methodology",
            styles["SectionTitle"]
        )
    )

    elements.append(
        Paragraph(
            "Electricity costs are calculated using recorded "
            "tariff rates. Estimated savings compare total "
            "consumption costs with grid import costs. "
            "Fixed charges and taxes are not included. "
            "Carbon estimates use a constant emission factor. "
            "The reporting period is interpreted in UTC.",
            styles["Normal"]
        )
    )

    # Build PDF
    document.build(elements)

    return str(path)


def generate_comparison_summary(
    data: pd.DataFrame,
    start_date: str,
    end_date: str,
    meter_id: str | None = None,
    emission_factor: float = 0.074,
    previous_start_date: str | None = None,
    previous_end_date: str | None = None
) -> dict:

    start = pd.to_datetime(start_date, utc=True)
    end = pd.to_datetime(end_date, utc=True)

    if pd.isna(start) or pd.isna(end) or start > end:
        raise ValueError("Invalid current period")

    # Calculate current period duration
    duration = (end - start).days + 1

    # Both custom dates must be provided together
    if (
        (previous_start_date is None) !=
        (previous_end_date is None)
    ):
        raise ValueError(
            "Both previous period dates are required"
        )

    # Automatic comparison period
    if previous_start_date is None:

        previous_end = start - pd.Timedelta(days=1)

        previous_start = (
            start - pd.Timedelta(days=duration)
        )

    else:

        previous_start = pd.to_datetime(
            previous_start_date,
            utc=True
        )

        previous_end = pd.to_datetime(
            previous_end_date,
            utc=True
        )

    # Validate previous period
    if (
        pd.isna(previous_start) or
        pd.isna(previous_end) or
        previous_start > previous_end
    ):
        raise ValueError("Invalid previous period")

    if previous_end >= start:
        raise ValueError("Comparison periods cannot overlap")

    previous_duration = (
        previous_end - previous_start
    ).days + 1

    if previous_duration != duration:
        raise ValueError(
            "Comparison periods must have equal duration"
        )

    previous_start_date = previous_start.strftime("%Y-%m-%d")
    previous_end_date = previous_end.strftime("%Y-%m-%d")

    # Filter both periods
    current_data = filter_report_data(
        data,
        start_date,
        end_date,
        meter_id
    )

    previous_data = filter_report_data(
        data,
        previous_start_date,
        previous_end_date,
        meter_id
    )

    # Check meter consistency
    if set(current_data["meter_id"]) != set(
        previous_data["meter_id"]
    ):
        raise ValueError(
            "Both periods must contain the same meters"
        )

    # Reuse variance.py
    comparison = compare_periods(
        current_data,
        previous_data,
        emission_factor
    )

    return {
        "current_period": {
            "start_date": start_date,
            "end_date": end_date,
            "total_readings": len(current_data)
        },
        "previous_period": {
            "start_date": previous_start_date,
            "end_date": previous_end_date,
            "total_readings": len(previous_data)
        },
        "metrics": comparison
    }

def create_comparison_table(comparison: dict) -> Table:

    rows = [
        ["Indicator", "Previous", "Current", "Change"]
    ]

    labels = {
        "energy_consumption": "Energy (kWh)",
        "grid_import": "Grid import (kWh)",
        "electricity_cost": "Cost (EUR)",
        "carbon_emissions": "Carbon (kg CO2e)"
    }

    for metric, result in comparison["metrics"].items():

        percentage = result["percentage_variance"]

        if percentage is None:
            percentage_text = "N/A"
        else:
            percentage_text = f"{percentage:+.2f}%"

        rows.append([
            labels[metric],
            f"{result['previous_value']:,.2f}",
            f"{result['current_value']:,.2f}",
            percentage_text
        ])

    table = Table(
        rows,
        colWidths=[180, 100, 100, 100],
        repeatRows=1
    )

    table.setStyle(TableStyle([
        (
            "BACKGROUND", (0, 0), (-1, 0),
            colors.HexColor("#153C48")
        ),
        (
            "TEXTCOLOR", (0, 0), (-1, 0),
            colors.white
        ),
        (
            "FONTNAME", (0, 0), (-1, 0),
            "Helvetica-Bold"
        ),
        (
            "FONTNAME", (0, 1), (-1, -1),
            "Helvetica"
        ),
        (
            "FONTSIZE", (0, 0), (-1, -1), 10
        ),
        (
            "ALIGN", (1, 1), (-1, -1), "RIGHT"
        ),
        (
            "ROWBACKGROUNDS", (0, 1), (-1, -1),
            [
                colors.HexColor("#F0F6F5"),
                colors.white
            ]
        ),
        (
            "TOPPADDING", (0, 0), (-1, -1), 8
        ),
        (
            "BOTTOMPADDING", (0, 0), (-1, -1), 8
        )
    ]))

    # Apply colors according to metric variation
    for index, result in enumerate(
        comparison["metrics"].values(),
        start=1
    ):

        percentage = result["percentage_variance"]

        if percentage is None:
            color = colors.grey

        elif percentage < 0:
            color = colors.HexColor("#167D69")

        elif percentage > 0:
            color = colors.HexColor("#DC2626")

        else:
            color = colors.black

        table.setStyle(TableStyle([
            (
                "TEXTCOLOR",
                (3, index),
                (3, index),
                color
            )
        ]))

    return table
