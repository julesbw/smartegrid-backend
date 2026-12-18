"""Isolated CSV and PDF report generation.

The functions write only when explicitly called by a future service.  They do
not create report jobs, persist alert state, or register public endpoints.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Spacer, Table, TableStyle, Paragraph

from app.analytics.business.alerts import detect_threshold_alerts
from app.analytics.business.carbon import calculate_carbon_analysis
from app.analytics.business.cost import calculate_cost_analysis
from app.analytics.business.energy import (
    calculate_energy_summary,
    calculate_observed_peak_power,
    calculate_time_weighted_average_power,
)
from app.analytics.business.providers import (
    CarbonProvider,
    MissingContextError,
    TariffProvider,
)
from app.analytics.business.variance import compare_periods
from app.analytics.business.validation import (
    prepare_dataframe,
    validate_numeric_columns,
)


def _parse_naive_date(value: str | date | datetime) -> date:
    if isinstance(value, datetime):
        if value.tzinfo is not None and value.utcoffset() is not None:
            raise ValueError("Report dates require an explicit timezone policy")
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid report date") from exc


def _format_report_boundary(value: str | date | datetime) -> str:
    if isinstance(value, datetime):
        if value.tzinfo is not None and value.utcoffset() is not None:
            raise ValueError("Report dates require an explicit timezone policy")
        timespec = "microseconds" if value.microsecond else "seconds"
        return value.isoformat(timespec=timespec)
    return _parse_naive_date(value).isoformat()


def filter_report_data(
    data: pd.DataFrame,
    start_date: str | date | datetime,
    end_date: str | date | datetime,
    meter_id: str | None = None,
) -> pd.DataFrame:
    """Filter inclusive calendar dates using naive source timestamps."""

    frame = prepare_dataframe(
        data,
        required_columns=["meter_id", "timestamp"],
    )
    start = datetime.combine(_parse_naive_date(start_date), time.min)
    end = datetime.combine(
        _parse_naive_date(end_date) + timedelta(days=1),
        time.min,
    )
    if start >= end:
        raise ValueError("Invalid report period")

    result = frame.loc[
        (frame["timestamp"] >= start)
        & (frame["timestamp"] < end)
    ].copy()
    if meter_id is not None:
        result = result.loc[result["meter_id"] == meter_id].copy()
    return result.sort_values(["timestamp", "meter_id"]).reset_index(drop=True)


def _optional_cost(frame: pd.DataFrame, provider: TariffProvider | None):
    if provider is None:
        return None
    try:
        return calculate_cost_analysis(frame, provider)
    except MissingContextError:
        return None


def _optional_carbon(frame: pd.DataFrame, provider: CarbonProvider | None):
    if provider is None:
        return None
    try:
        return calculate_carbon_analysis(frame, provider)
    except MissingContextError:
        return None


def generate_report_summary(
    data: pd.DataFrame,
    start_date: str | date | datetime,
    end_date: str | date | datetime,
    meter_id: str | None = None,
    tariff_provider: TariffProvider | None = None,
    carbon_provider: CarbonProvider | None = None,
    thresholds: dict[str, float] | None = None,
) -> dict[str, Any]:
    frame = filter_report_data(data, start_date, end_date, meter_id)
    energy = calculate_energy_summary(frame)
    cost = _optional_cost(frame, tariff_provider)
    carbon = _optional_carbon(frame, carbon_provider)
    alerts = (
        detect_threshold_alerts(frame, thresholds)
        if thresholds and not frame.empty
        else ()
    )
    return {
        "reading_count": len(frame),
        "energy": energy,
        "meter_ids": sorted(frame["meter_id"].astype(str).unique().tolist()),
        "source_coverage_seconds": (
            int(frame["interval_seconds"].sum())
            if "interval_seconds" in frame.columns
            else None
        ),
        "measurement_intervals_seconds": (
            sorted(int(value) for value in frame["interval_seconds"].unique())
            if "interval_seconds" in frame.columns
            else []
        ),
        "average_power_w": (
            calculate_time_weighted_average_power(frame)
            if {"energy_kwh", "interval_seconds"}.issubset(frame.columns)
            else None
        ),
        "observed_peak_power_w": (
            calculate_observed_peak_power(frame)
            if "power_w" in frame.columns
            else None
        ),
        "cost": cost,
        "carbon": carbon,
        "alerts": alerts,
        "meter_id": meter_id,
        "start_date": _format_report_boundary(start_date),
        "end_date": _format_report_boundary(end_date),
    }


def _row_cost_context(
    frame: pd.DataFrame,
    tariff_provider: TariffProvider | None,
) -> pd.DataFrame:
    result = frame.copy()
    result["grid_cost_eur"] = None
    result["export_revenue_eur"] = None
    result["net_cost_eur"] = None
    if tariff_provider is None:
        return result

    grid_cost: list[float | None] = []
    export_revenue: list[float | None] = []
    for row in result.itertuples(index=False):
        values = row._asdict()
        quote = tariff_provider.quote(
            str(values["meter_id"]), values["timestamp"]
        )
        if quote is None:
            grid_cost.append(None)
            export_revenue.append(None)
            continue
        grid_cost.append(
            float(values["grid_import_kwh"]) * quote.import_rate_eur_per_kwh
        )
        exported = float(values["grid_export_kwh"])
        if exported > 0 and quote.export_rate_eur_per_kwh is None:
            export_revenue.append(None)
        else:
            export_revenue.append(
                exported * (quote.export_rate_eur_per_kwh or 0.0)
            )

    result["grid_cost_eur"] = grid_cost
    result["export_revenue_eur"] = export_revenue
    result["net_cost_eur"] = [
        None if gross is None or revenue is None else gross - revenue
        for gross, revenue in zip(grid_cost, export_revenue)
    ]
    return result


def generate_csv_report(
    data: pd.DataFrame,
    start_date: str | date | datetime,
    end_date: str | date | datetime,
    output_path: str | Path,
    meter_id: str | None = None,
    tariff_provider: TariffProvider | None = None,
    carbon_provider: CarbonProvider | None = None,
) -> str:
    frame = filter_report_data(data, start_date, end_date, meter_id)
    validate_numeric_columns(
        frame,
        [
            "energy_kwh",
            "grid_import_kwh",
            "grid_export_kwh",
        ],
    )
    frame = _row_cost_context(frame, tariff_provider)
    frame["carbon_emissions_kg_co2e"] = None
    if carbon_provider is not None:
        emissions: list[float | None] = []
        for row in frame.itertuples(index=False):
            values = row._asdict()
            quote = carbon_provider.quote(
                str(values["meter_id"]), values["timestamp"]
            )
            if quote is None:
                emissions.append(None)
            elif quote.emissions_kg_co2e is not None:
                emissions.append(quote.emissions_kg_co2e)
            else:
                emissions.append(
                    float(values["grid_import_kwh"])
                    * float(quote.factor_kg_co2e_per_kwh)
                )
        frame["carbon_emissions_kg_co2e"] = emissions

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)
    return str(path)


def generate_pdf_report(
    data: pd.DataFrame,
    start_date: str | date | datetime,
    end_date: str | date | datetime,
    output_path: str | Path,
    meter_id: str | None = None,
    tariff_provider: TariffProvider | None = None,
    carbon_provider: CarbonProvider | None = None,
    thresholds: dict[str, float] | None = None,
) -> str:
    summary = generate_report_summary(
        data,
        start_date,
        end_date,
        meter_id=meter_id,
        tariff_provider=tariff_provider,
        carbon_provider=carbon_provider,
        thresholds=thresholds,
    )
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    styles = getSampleStyleSheet()
    document = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        rightMargin=15 * mm,
        leftMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
    )
    energy = summary["energy"]
    cost = summary["cost"]
    carbon = summary["carbon"]
    rows = [
        ["Metric", "Value"],
        ["Selected meters", ", ".join(summary["meter_ids"]) or "None"],
        ["Readings", str(summary["reading_count"])],
        ["Energy (kWh)", f"{energy['total_energy_kwh']:.6f}"],
        ["Solar generation (kWh)", f"{energy['solar_generation_kwh']:.6f}"],
        ["Grid import (kWh)", f"{energy['grid_import_kwh']:.6f}"],
        ["Grid export (kWh)", f"{energy['grid_export_kwh']:.6f}"],
        [
            "Average power (W; duration-weighted)",
            "Unavailable" if summary["average_power_w"] is None
            else f"{summary['average_power_w']:.2f}",
        ],
        [
            "Highest observed meter power (W)",
            "Unavailable" if summary["observed_peak_power_w"] is None
            else f"{summary['observed_peak_power_w']:.2f}",
        ],
        [
            "Source duration summed across meters (seconds)",
            "Unavailable" if summary["source_coverage_seconds"] is None
            else str(summary["source_coverage_seconds"]),
        ],
        [
            "Persisted measurement intervals (seconds)",
            ", ".join(map(str, summary["measurement_intervals_seconds"]))
            or "Unavailable",
        ],
        [
            "Gross import cost (EUR)",
            "Unavailable" if cost is None else f"{cost.total_cost_eur:.4f}",
        ],
        [
            "Export revenue (EUR)",
            "Unavailable" if cost is None else f"{cost.export_revenue_eur:.4f}",
        ],
        [
            "Net electricity cost (EUR)",
            "Unavailable" if cost is None else f"{cost.net_cost_eur:.4f}",
        ],
        [
            "Carbon (kg CO2e)",
            "Unavailable" if carbon is None
            else f"{carbon.carbon_emissions_kg_co2e:.4f}",
        ],
        ["Threshold alerts", str(len(summary["alerts"]))],
    ]
    table = Table(rows, colWidths=[90 * mm, 70 * mm])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#153C48")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.HexColor("#F0F6F5"), colors.white]),
    ]))
    story = [
        Paragraph("SmartEGrid Business Logic Report", styles["Title"]),
        Paragraph(
            f"Period: {summary['start_date']} to {summary['end_date']}",
            styles["Normal"],
        ),
        Spacer(1, 8),
        table,
    ]
    document.build(story)
    return str(path)


def generate_comparison_summary(
    data: pd.DataFrame,
    start_date: str | date | datetime,
    end_date: str | date | datetime,
    meter_id: str | None = None,
    previous_start_date: str | date | datetime | None = None,
    previous_end_date: str | date | datetime | None = None,
    tariff_provider: TariffProvider | None = None,
    carbon_provider: CarbonProvider | None = None,
) -> dict[str, Any]:
    """Compare equal-length, non-overlapping calendar periods."""

    current_start = _parse_naive_date(start_date)
    current_end = _parse_naive_date(end_date)
    if current_start > current_end:
        raise ValueError("Invalid current period")

    duration = (current_end - current_start).days + 1
    if (previous_start_date is None) != (previous_end_date is None):
        raise ValueError("Both previous period dates are required")

    if previous_start_date is None:
        previous_end = current_start - timedelta(days=1)
        previous_start = previous_end - timedelta(days=duration - 1)
    else:
        previous_start = _parse_naive_date(previous_start_date)
        previous_end = _parse_naive_date(previous_end_date)

    previous_duration = (previous_end - previous_start).days + 1
    if previous_start > previous_end or previous_duration != duration:
        raise ValueError("Comparison periods must have equal duration")
    if previous_end >= current_start:
        raise ValueError("Comparison periods cannot overlap")

    current = filter_report_data(data, current_start, current_end, meter_id)
    previous = filter_report_data(data, previous_start, previous_end, meter_id)
    if set(current["meter_id"]) != set(previous["meter_id"]):
        raise ValueError("Both periods must contain the same meters")

    return {
        "current_period": {
            "start_date": str(current_start),
            "end_date": str(current_end),
            "total_readings": len(current),
        },
        "previous_period": {
            "start_date": str(previous_start),
            "end_date": str(previous_end),
            "total_readings": len(previous),
        },
        "metrics": compare_periods(
            current,
            previous,
            tariff_provider=tariff_provider,
            carbon_provider=carbon_provider,
        ),
    }
