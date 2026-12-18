import asyncio
import csv
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from app.analytics.business.adapter import BusinessLogicAdapter
from app.analytics.business.alerts import (
    deterministic_alert_id,
    detect_threshold_alerts,
)
from app.analytics.business.aggregation import (
    OverlappingObservationError,
    PartialObservationError,
    aggregate_readings,
)
from app.analytics.business.carbon import calculate_carbon_analysis
from app.analytics.business.cost import calculate_cost_analysis
from app.analytics.business.energy import (
    calculate_energy_analysis,
    calculate_observed_peak_power,
    calculate_time_weighted_average_power,
)
from app.analytics.business.providers import (
    DataFrameCarbonProvider,
    DataFrameTariffProvider,
    MissingContextError,
    StaticCarbonProvider,
    StaticTariffProvider,
    TariffQuote,
)
from app.analytics.business.reports import (
    generate_comparison_summary,
    generate_csv_report,
    generate_pdf_report,
)
from app.analytics.business.variance import calculate_variance, compare_periods
from app.contracts.analytics import AnalyticsRequest
from app.contracts.intervals import AggregationSpec, IncompleteWindowPolicy
from app.schemas.telemetry import TelemetryReading


def make_reading(
    meter_id: str = "M001",
    timestamp: datetime | str = "2026-01-01T00:00:00",
    interval_seconds: int = 900,
    power_w: float = 1000.0,
    energy_kwh: float | None = None,
    grid_import_kwh: float | None = None,
    grid_export_kwh: float = 0.0,
) -> TelemetryReading:
    if energy_kwh is None:
        energy_kwh = power_w * interval_seconds / 3_600_000
    if grid_import_kwh is None:
        grid_import_kwh = energy_kwh
    return TelemetryReading(
        schema_version="1.0",
        meter_id=meter_id,
        building_id=f"B{meter_id[1:]}",
        timestamp=timestamp,
        published_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        interval_seconds=interval_seconds,
        voltage_v=230.0,
        current_a=power_w / 230.0,
        power_factor=1.0,
        power_w=power_w,
        energy_kwh=energy_kwh,
        occupancy=1,
        temperature_c=20.0,
        solar_generation_kwh=0.0,
        battery_charge_kwh=0.0,
        battery_discharge_kwh=0.0,
        battery_soc_kwh=0.0,
        grid_import_kwh=grid_import_kwh,
        grid_export_kwh=grid_export_kwh,
    )


def make_request(
    readings: tuple[TelemetryReading, ...],
    interval_seconds: int = 900,
    policy: IncompleteWindowPolicy = IncompleteWindowPolicy.EXCLUDE,
    start: datetime = datetime(2026, 1, 1),
    end: datetime = datetime(2026, 1, 1, 1),
) -> AnalyticsRequest:
    return AnalyticsRequest(
        readings=readings,
        meter_ids=tuple(sorted({reading.meter_id for reading in readings}))
        or ("M001",),
        start=start,
        end=end,
        aggregation=AggregationSpec(interval_seconds, policy),
    )


class TestAggregation(unittest.TestCase):
    def test_four_quarter_hour_measurements_form_one_hour_window(self):
        readings = tuple(
            make_reading(
                timestamp=datetime(2026, 1, 1, 0, 15 * index),
                power_w=800 + index * 100,
            )
            for index in range(4)
        )

        windows = aggregate_readings(
            readings,
            AggregationSpec(3600),
            datetime(2026, 1, 1),
            datetime(2026, 1, 1, 1),
        )

        self.assertEqual(len(windows), 1)
        self.assertTrue(windows[0].complete)
        self.assertEqual(windows[0].coverage_seconds, 3600)
        self.assertAlmostEqual(windows[0].average_power_w, 950.0)
        self.assertEqual(windows[0].observed_peak_power_w, 1100.0)
        self.assertAlmostEqual(windows[0].total_energy_kwh, 0.95)

    def test_hourly_observation_is_not_distributed_to_quarter_hours(self):
        with self.assertRaises(PartialObservationError):
            aggregate_readings(
                (make_reading(interval_seconds=3600, power_w=3600),),
                AggregationSpec(900),
                datetime(2026, 1, 1),
                datetime(2026, 1, 1, 1),
            )

    def test_hourly_measurement_is_supported_as_hourly(self):
        windows = aggregate_readings(
            (make_reading(interval_seconds=3600, power_w=3600),),
            AggregationSpec(3600),
            datetime(2026, 1, 1),
            datetime(2026, 1, 1, 1),
        )
        self.assertEqual(len(windows), 1)
        self.assertEqual(windows[0].source_reading_count, 1)
        self.assertEqual(windows[0].coverage_seconds, 3600)

    def test_incomplete_window_policy_is_explicit(self):
        readings = tuple(
            make_reading(timestamp=datetime(2026, 1, 1, 0, 15 * index))
            for index in range(2)
        )
        start = datetime(2026, 1, 1)
        end = datetime(2026, 1, 1, 1)

        self.assertEqual(
            aggregate_readings(readings, AggregationSpec(3600), start, end),
            (),
        )
        partial = aggregate_readings(
            readings,
            AggregationSpec(3600, IncompleteWindowPolicy.INCLUDE_PARTIAL),
            start,
            end,
        )
        self.assertEqual(len(partial), 1)
        self.assertFalse(partial[0].complete)
        self.assertEqual(partial[0].coverage_seconds, 1800)

    def test_gaps_are_not_imputed(self):
        readings = (
            make_reading(timestamp=datetime(2026, 1, 1, 0, 0)),
            make_reading(timestamp=datetime(2026, 1, 1, 0, 30)),
        )
        partial = aggregate_readings(
            readings,
            AggregationSpec(3600, IncompleteWindowPolicy.INCLUDE_PARTIAL),
            datetime(2026, 1, 1),
            datetime(2026, 1, 1, 1),
        )
        self.assertEqual(partial[0].coverage_seconds, 1800)
        self.assertFalse(partial[0].complete)

    def test_overlapping_observations_are_rejected(self):
        with self.assertRaises(OverlappingObservationError):
            aggregate_readings(
                (
                    make_reading(timestamp=datetime(2026, 1, 1, 0, 0)),
                    make_reading(timestamp=datetime(2026, 1, 1, 0, 10)),
                ),
                AggregationSpec(3600),
                datetime(2026, 1, 1),
                datetime(2026, 1, 1, 1),
            )

    def test_duplicate_observations_are_rejected(self):
        reading = make_reading()
        with self.assertRaises(ValueError):
            aggregate_readings(
                (reading, reading),
                AggregationSpec(900),
                datetime(2026, 1, 1),
                datetime(2026, 1, 1, 1),
            )

    def test_meter_windows_are_independent(self):
        readings = (
            make_reading(meter_id="M001", power_w=500),
            make_reading(meter_id="M002", power_w=1500),
        )
        windows = aggregate_readings(
            readings,
            AggregationSpec(900),
            datetime(2026, 1, 1),
            datetime(2026, 1, 1, 1),
        )
        self.assertEqual([window.meter_id for window in windows], ["M001", "M002"])
        self.assertEqual([window.average_power_w for window in windows], [500.0, 1500.0])

    def test_aware_measurements_are_rejected_without_timezone_policy(self):
        with self.assertRaises(ValueError):
            aggregate_readings(
                (make_reading(timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc)),),
                AggregationSpec(900),
                datetime(2026, 1, 1),
                datetime(2026, 1, 1, 1),
            )


class TestCalculationsAndAdapter(unittest.IsolatedAsyncioTestCase):
    async def test_adapter_returns_typed_per_meter_results(self):
        readings = (
            make_reading(meter_id="M001", power_w=800),
            make_reading(meter_id="M002", power_w=1200),
        )
        adapter = BusinessLogicAdapter(
            tariff_provider=StaticTariffProvider(
                TariffQuote("peak", 0.25, 0.05)
            ),
            carbon_provider=StaticCarbonProvider(0.1),
            thresholds={"power_w": 1000},
        )

        results = await adapter.analyze(make_request(readings))

        self.assertEqual([result.meter_id for result in results], ["M001", "M002"])
        self.assertIsNotNone(results[0].cost)
        self.assertIsNotNone(results[0].carbon)
        self.assertEqual(len(results[1].alerts), 1)

    def test_energy_average_and_peak_preserve_observed_semantics(self):
        readings = (
            make_reading(interval_seconds=900, power_w=400),
            make_reading(
                timestamp=datetime(2026, 1, 1, 0, 15),
                interval_seconds=3600,
                power_w=800,
                energy_kwh=0.8,
            ),
        )
        frame = pd.DataFrame([reading.model_dump() for reading in readings])
        self.assertAlmostEqual(calculate_time_weighted_average_power(frame), 720.0)
        self.assertEqual(calculate_observed_peak_power(frame), 800.0)
        analysis = calculate_energy_analysis(frame)
        self.assertAlmostEqual(analysis.total_energy_kwh, 0.9)

    def test_missing_tariff_and_carbon_context_remains_unavailable(self):
        frame = pd.DataFrame([make_reading().model_dump()])
        self.assertIsNone(calculate_cost_analysis(frame, None))
        self.assertIsNone(calculate_carbon_analysis(frame, None))

    def test_cost_distinguishes_import_cost_export_revenue_and_net(self):
        frame = pd.DataFrame([
            make_reading(
                energy_kwh=0.5,
                grid_import_kwh=0.4,
                grid_export_kwh=0.1,
            ).model_dump()
        ])
        result = calculate_cost_analysis(
            frame,
            StaticTariffProvider(TariffQuote("peak", 0.25, 0.05)),
        )
        self.assertAlmostEqual(result.total_cost_eur, 0.1)
        self.assertAlmostEqual(result.export_revenue_eur, 0.005)
        self.assertAlmostEqual(result.net_cost_eur, 0.095)
        self.assertAlmostEqual(result.theoretical_cost_eur, 0.125)

    def test_export_without_explicit_compensation_keeps_cost_unavailable(self):
        frame = pd.DataFrame([
            make_reading(
                energy_kwh=0.5,
                grid_import_kwh=0.4,
                grid_export_kwh=0.1,
            ).model_dump()
        ])
        with self.assertRaises(MissingContextError):
            calculate_cost_analysis(
                frame,
                StaticTariffProvider(TariffQuote("peak", 0.25)),
            )

    def test_tariff_dataset_boundaries_are_explicit(self):
        first = make_reading(timestamp=datetime(2026, 1, 1, 6, 0))
        second = make_reading(timestamp=datetime(2026, 1, 1, 7, 0))
        context = pd.DataFrame([
            {
                "meter_id": "M001",
                "timestamp": first.timestamp,
                "tariff_band": "off_peak",
                "tariff_rate_eur_per_kwh": 0.18,
            },
            {
                "meter_id": "M001",
                "timestamp": second.timestamp,
                "tariff_band": "peak",
                "tariff_rate_eur_per_kwh": 0.25,
            },
        ])
        provider = DataFrameTariffProvider(context)
        self.assertEqual(provider.quote("M001", first.timestamp).band, "off_peak")
        self.assertEqual(provider.quote("M001", second.timestamp).band, "peak")

    def test_reference_carbon_provider_does_not_infer_factor(self):
        reading = make_reading()
        context = pd.DataFrame([
            {
                "meter_id": "M001",
                "timestamp": reading.timestamp,
                "grid_emissions_kg_co2e": 0.01,
            }
        ])
        result = calculate_carbon_analysis(
            pd.DataFrame([reading.model_dump()]),
            DataFrameCarbonProvider(context),
        )
        self.assertAlmostEqual(result.carbon_emissions_kg_co2e, 0.01)
        self.assertEqual(result.method, "reference")

    def test_variance_handles_non_positive_previous_values(self):
        result = calculate_variance(2.0, 0.0)
        self.assertEqual(result.absolute_variance, 2.0)
        self.assertIsNone(result.percentage_variance)

    def test_period_comparison_keeps_optional_metrics_contextual(self):
        current = pd.DataFrame([
            make_reading(timestamp=datetime(2026, 1, 2)).model_dump()
        ])
        previous = pd.DataFrame([
            make_reading(timestamp=datetime(2026, 1, 1)).model_dump()
        ])
        result = compare_periods(current, previous)
        self.assertEqual(
            set(result), {"energy_consumption", "grid_import"}
        )

    def test_alert_identifier_is_deterministic_and_not_notification_delivery(self):
        reading = make_reading(power_w=2000)
        frame = pd.DataFrame([reading.model_dump()])
        alerts = detect_threshold_alerts(frame, {"power_w": 1000})
        self.assertEqual(
            alerts[0].alert_id,
            deterministic_alert_id("M001", reading.timestamp, "power_w"),
        )
        self.assertFalse(alerts[0].notification_sent)


class TestReports(unittest.TestCase):
    def test_csv_and_pdf_reports_are_isolated_and_explicit(self):
        readings = [make_reading()]
        frame = pd.DataFrame([reading.model_dump() for reading in readings])
        tariff = StaticTariffProvider(TariffQuote("off_peak", 0.18, 0.02))
        carbon = StaticCarbonProvider(0.1)

        with tempfile.TemporaryDirectory() as directory:
            csv_path = Path(directory) / "report.csv"
            pdf_path = Path(directory) / "report.pdf"
            self.assertEqual(
                generate_csv_report(
                    frame,
                    "2026-01-01",
                    "2026-01-01",
                    csv_path,
                    tariff_provider=tariff,
                    carbon_provider=carbon,
                ),
                str(csv_path),
            )
            self.assertEqual(
                generate_pdf_report(
                    frame,
                    "2026-01-01",
                    "2026-01-01",
                    pdf_path,
                    tariff_provider=tariff,
                    carbon_provider=carbon,
                ),
                str(pdf_path),
            )
            self.assertTrue(csv_path.exists())
            self.assertTrue(pdf_path.exists())
            self.assertGreater(pdf_path.stat().st_size, 0)

    def test_csv_report_leaves_unpriced_export_results_empty(self):
        reading = make_reading(grid_export_kwh=0.1)
        frame = pd.DataFrame([reading.model_dump()])
        tariff = StaticTariffProvider(TariffQuote("off_peak", 0.18))

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "report.csv"
            generate_csv_report(
                frame,
                "2026-01-01",
                "2026-01-01",
                path,
                tariff_provider=tariff,
            )
            with path.open(newline="") as source:
                row = next(csv.DictReader(source))

        self.assertAlmostEqual(float(row["grid_cost_eur"]), reading.grid_import_kwh * 0.18)
        self.assertEqual(row["export_revenue_eur"], "")
        self.assertEqual(row["net_cost_eur"], "")

    def test_comparison_summary_uses_equal_non_overlapping_periods(self):
        frame = pd.DataFrame([
            make_reading(timestamp=datetime(2026, 1, 1)).model_dump(),
            make_reading(timestamp=datetime(2026, 1, 2)).model_dump(),
        ])
        result = generate_comparison_summary(
            frame,
            "2026-01-02",
            "2026-01-02",
            previous_start_date="2026-01-01",
            previous_end_date="2026-01-01",
        )
        self.assertIn("energy_consumption", result["metrics"])


if __name__ == "__main__":
    unittest.main()
