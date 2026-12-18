import unittest

from datetime import datetime, timedelta

import pandas as pd

from app.contracts.analytics import AnalyticsRequest
from app.contracts.intervals import (
    AggregationSpec,
    IncompleteWindowPolicy,
    MEASUREMENT_INTERVAL_15_MINUTES_SECONDS,
    MEASUREMENT_INTERVAL_60_MINUTES_SECONDS
)
from simulator.meter import VirtualMeter

from tests.test_telemetry_repository import create_reading


def simulator_rows(interval_seconds):

    start = datetime(2026, 1, 1)

    return pd.DataFrame([
        {
            "timestamp": start,
            "building_id": "B001",
            "voltage_v": 230.0,
            "current_a": 1.0,
            "power_factor": 1.0,
            "power_w": 230.0,
            "energy_kwh": 0.0575,
            "occupancy": 1,
            "temperature_c": 20.0,
            "solar_generation_kwh": 0.0,
            "battery_charge_kwh": 0.0,
            "battery_discharge_kwh": 0.0,
            "battery_soc_kwh": 0.0,
            "grid_import_kwh": 0.0575,
            "grid_export_kwh": 0.0
        },
        {
            "timestamp": start + timedelta(seconds=interval_seconds),
            "building_id": "B001",
            "voltage_v": 230.0,
            "current_a": 1.0,
            "power_factor": 1.0,
            "power_w": 230.0,
            "energy_kwh": 0.0575,
            "occupancy": 1,
            "temperature_c": 20.0,
            "solar_generation_kwh": 0.0,
            "battery_charge_kwh": 0.0,
            "battery_discharge_kwh": 0.0,
            "battery_soc_kwh": 0.0,
            "grid_import_kwh": 0.0575,
            "grid_export_kwh": 0.0
        }
    ])


class TestPhase1Contracts(unittest.TestCase):

    def test_aggregation_spec_supports_standard_intervals(self):

        quarter_hour = AggregationSpec(
            MEASUREMENT_INTERVAL_15_MINUTES_SECONDS
        )

        hourly = AggregationSpec(
            MEASUREMENT_INTERVAL_60_MINUTES_SECONDS,
            incomplete_window_policy=(
                IncompleteWindowPolicy.INCLUDE_PARTIAL
            )
        )

        self.assertEqual(quarter_hour.interval_seconds, 900)
        self.assertEqual(hourly.interval_seconds, 3600)
        self.assertEqual(
            hourly.incomplete_window_policy,
            IncompleteWindowPolicy.INCLUDE_PARTIAL
        )

    def test_analysis_request_is_explicitly_multi_meter(self):

        request = AnalyticsRequest(
            readings=(
                create_reading(meter_id="M001"),
                create_reading(meter_id="M002")
            ),
            meter_ids=("M001", "M002"),
            start=datetime(2026, 1, 1),
            end=datetime(2026, 1, 2),
            aggregation=AggregationSpec(3600)
        )

        self.assertEqual(request.meter_ids, ("M001", "M002"))
        self.assertEqual(request.aggregation.interval_seconds, 3600)

    def test_analysis_request_rejects_out_of_scope_reading(self):

        with self.assertRaises(ValueError):

            AnalyticsRequest(
                readings=(create_reading(meter_id="M002"),),
                meter_ids=("M001",),
                start=datetime(2026, 1, 1),
                end=datetime(2026, 1, 2),
                aggregation=AggregationSpec(900)
            )

    def test_virtual_meter_derives_15_minute_measurement_interval(self):

        meter = VirtualMeter(
            meter_id="M001",
            readings=simulator_rows(900)
        )

        self.assertEqual(
            meter.next_reading()["interval_seconds"],
            900
        )

    def test_virtual_meter_derives_hourly_measurement_interval(self):

        meter = VirtualMeter(
            meter_id="M001",
            readings=simulator_rows(3600)
        )

        self.assertEqual(
            meter.next_reading()["interval_seconds"],
            3600
        )

    def test_virtual_meter_rejects_metadata_relabeling(self):

        with self.assertRaises(ValueError):

            VirtualMeter(
                meter_id="M001",
                readings=simulator_rows(900),
                measurement_interval_seconds=3600
            )


if __name__ == "__main__":

    unittest.main()
