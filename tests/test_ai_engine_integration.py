import unittest
from datetime import datetime, timedelta, timezone

import pandas as pd

from app.analytics.ai.adapter import AIEngineAdapter
from app.analytics.ai.engine import analyze_hourly
from app.analytics.ai.mapping import map_request_to_hourly_batches
from app.analytics.ai.types import AIAnalysisMode
from app.contracts.analytics import AIAnalysisResult, AnalyticsRequest
from app.contracts.intervals import AggregationSpec
from app.schemas.telemetry import TelemetryReading


def make_reading(
    meter_id="M001",
    timestamp=datetime(2026, 1, 1),
    interval_seconds=3600,
    energy_kwh=1.0,
    occupancy=0,
    temperature_c=20.0,
):
    power_w=energy_kwh * 3_600_000 / interval_seconds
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
        occupancy=occupancy,
        temperature_c=temperature_c,
        solar_generation_kwh=0.0,
        battery_charge_kwh=0.0,
        battery_discharge_kwh=0.0,
        battery_soc_kwh=0.0,
        grid_import_kwh=energy_kwh,
        grid_export_kwh=0.0,
    )


def make_request(readings, start, end):
    return AnalyticsRequest(
        readings=tuple(readings),
        meter_ids=tuple(sorted({reading.meter_id for reading in readings}))
        or ("M001",),
        start=start,
        end=end,
        aggregation=AggregationSpec(3600),
    )


class TestAIInputMapping(unittest.TestCase):
    def test_15_minute_sources_aggregate_to_one_complete_hour(self):
        readings = tuple(
            make_reading(
                timestamp=datetime(2026, 1, 1) + timedelta(minutes=15 * index),
                interval_seconds=900,
                energy_kwh=0.25,
                occupancy=1 if index == 2 else 0,
                temperature_c=10.0 + index,
            )
            for index in range(4)
        )
        batches = map_request_to_hourly_batches(
            make_request(readings, datetime(2026, 1, 1), datetime(2026, 1, 1, 1))
        )
        batch = batches[0]
        self.assertEqual(batch.source_interval_seconds, 900)
        self.assertEqual(batch.analysis_interval_seconds, 3600)
        self.assertEqual(batch.source_reading_count, 4)
        self.assertEqual(batch.complete_window_count, 1)
        self.assertEqual(batch.frame.loc[0, "energy_kwh"], 1.0)
        self.assertTrue(batch.frame.loc[0, "occupied"])
        self.assertAlmostEqual(batch.frame.loc[0, "temperature"], 11.5)

    def test_hourly_source_is_used_directly_without_four_sample_requirement(self):
        reading = make_reading(interval_seconds=3600, energy_kwh=4.0)
        batch = map_request_to_hourly_batches(
            make_request((reading,), datetime(2026, 1, 1), datetime(2026, 1, 1, 1))
        )[0]
        self.assertEqual(batch.source_interval_seconds, 3600)
        self.assertEqual(batch.complete_window_count, 1)
        self.assertEqual(batch.frame.loc[0, "energy_kwh"], 4.0)

    def test_missing_hour_is_preserved_as_a_gap(self):
        readings = (
            make_reading(timestamp=datetime(2026, 1, 1, 0)),
            make_reading(timestamp=datetime(2026, 1, 1, 2)),
        )
        batch = map_request_to_hourly_batches(
            make_request(readings, datetime(2026, 1, 1), datetime(2026, 1, 1, 3))
        )[0]
        self.assertEqual(
            list(batch.frame["timestamp"]),
            [pd.Timestamp("2026-01-01 00:00"), pd.Timestamp("2026-01-01 02:00")],
        )
        self.assertEqual(batch.complete_window_count, 2)

    def test_incomplete_history_is_not_classified_as_normal(self):
        reading = make_reading(interval_seconds=900, energy_kwh=0.25)
        request = make_request(
            (reading,),
            datetime(2026, 1, 1),
            datetime(2026, 1, 1, 1),
        )
        execution = __import__(
            "asyncio"
        ).run(AIEngineAdapter().analyze_with_evidence(request))[0]
        self.assertEqual(execution.complete_window_count, 0)
        self.assertTrue(execution.insufficient_history)
        self.assertEqual(execution.result.consumption_trends, ())
        self.assertEqual(
            execution.result.recommendations[0].category,
            "Insufficient Data",
        )


class TestAIAdapter(unittest.IsolatedAsyncioTestCase):
    async def test_multiple_meters_have_independent_results(self):
        readings = (
            make_reading(meter_id="M001", energy_kwh=1.0),
            make_reading(meter_id="M002", energy_kwh=3.0),
        )
        result = await AIEngineAdapter().analyze(
            make_request(readings, datetime(2026, 1, 1), datetime(2026, 1, 1, 1))
        )
        self.assertEqual([item.meter_id for item in result], ["M001", "M002"])
        self.assertTrue(all(isinstance(item, AIAnalysisResult) for item in result))
        self.assertEqual(result[0].summary.total_energy_kwh, 1.0)
        self.assertEqual(result[1].summary.total_energy_kwh, 3.0)

    async def test_live_mode_excludes_retrospective_profiles(self):
        readings = tuple(
            make_reading(
                timestamp=datetime(2026, 1, 1) + timedelta(days=index),
                energy_kwh=1.0 + index * 0.1,
                occupancy=1,
            )
            for index in range(6)
        )
        request = make_request(
            readings,
            datetime(2026, 1, 1),
            datetime(2026, 1, 7),
        )
        batch = await AIEngineAdapter(
            mode=AIAnalysisMode.RETROSPECTIVE_BATCH
        ).analyze(request)
        live = await AIEngineAdapter(
            mode=AIAnalysisMode.LIVE_CAUSAL
        ).analyze(request)
        self.assertTrue(batch[0].hourly_profile)
        self.assertEqual(live[0].hourly_profile, ())
        self.assertIsNone(live[0].load_shifting)
        self.assertEqual(live[0].recommendations, ())

    async def test_alert_and_result_ids_are_stable_but_not_public_fields(self):
        readings = tuple(
            make_reading(
                timestamp=datetime(2026, 1, 1) + timedelta(days=index),
                energy_kwh=10.0 if index == 5 else 1.0,
            )
            for index in range(6)
        )
        request = make_request(
            readings,
            datetime(2026, 1, 1),
            datetime(2026, 1, 7),
        )
        adapter = AIEngineAdapter()
        first = (await adapter.analyze_with_evidence(request))[0]
        second = (await adapter.analyze_with_evidence(request))[0]
        self.assertEqual(first.result_id, second.result_id)
        self.assertEqual(first.alert_ids, second.alert_ids)
        self.assertTrue(first.alert_ids)
        self.assertTrue(all(alert.alert_type.startswith("ai_") for alert in first.result.alerts))


class TestAICausalLeakage(unittest.TestCase):
    def test_future_observation_does_not_change_prior_causal_baselines(self):
        prefix = pd.DataFrame({
            "timestamp": [
                datetime(2026, 1, 1) + timedelta(days=index)
                for index in range(6)
            ],
            "energy_kwh": [1.0, 1.0, 1.0, 1.0, 3.0, 1.0],
            "occupied": [False] * 6,
            "temperature": [20.0] * 6,
        })
        future = pd.DataFrame({
            "timestamp": [datetime(2026, 1, 7)],
            "energy_kwh": [100.0],
            "occupied": [False],
            "temperature": [20.0],
        })
        first = analyze_hourly(prefix, meter_id="M001").results
        second = analyze_hourly(
            pd.concat([prefix, future], ignore_index=True),
            meter_id="M001",
        ).results
        pd.testing.assert_frame_equal(
            first[["baseline", "threshold", "anomaly"]].reset_index(drop=True),
            second.iloc[: len(first)][["baseline", "threshold", "anomaly"]]
            .reset_index(drop=True),
            check_dtype=False,
        )

    def test_dataset_anomaly_labels_are_not_engine_inputs(self):
        data = pd.DataFrame({
            "timestamp": [datetime(2026, 1, 1) + timedelta(days=index) for index in range(4)],
            "energy_kwh": [1.0, 1.0, 1.0, 1.0],
            "occupied": [False] * 4,
            "temperature": [20.0] * 4,
            "anomaly": [True, True, True, True],
            "anomaly_type": ["dataset_label"] * 4,
        })
        output = analyze_hourly(data, meter_id="M001")
        self.assertEqual(int(output.results["anomaly"].sum()), 0)


if __name__ == "__main__":
    unittest.main()
