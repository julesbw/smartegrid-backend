import os
import unittest
from datetime import datetime
from unittest.mock import patch

import pandas as pd

from simulator.data_loader import DataLoader
from simulator.main import replay_bounds_from_environment
from simulator.meter import VirtualMeter


class SimulatorReplayTests(unittest.TestCase):

    def test_default_window_preserves_complete_dataset(self):
        loader = DataLoader()

        self.assertEqual(len(loader.get_all_data()), 6720)
        self.assertEqual(loader.get_meter_ids(), [f"M{index:03d}" for index in range(1, 11)])
        self.assertEqual(
            [len(loader.get_meter_data(meter_id)) for meter_id in loader.get_meter_ids()],
            [672] * 10,
        )

    def test_replay_window_is_half_open_and_keeps_source_interval(self):
        preload = DataLoader(
            start="2026-01-01T00:00:00",
            end="2026-01-07T00:00:00",
        )
        live_day = DataLoader(
            start="2026-01-07T00:00:00",
            end="2026-01-08T00:00:00",
        )

        self.assertEqual(len(preload.get_all_data()), 5760)
        self.assertEqual(len(live_day.get_all_data()), 960)
        self.assertEqual(
            live_day.get_all_data()["timestamp"].min().isoformat(),
            "2026-01-07T00:00:00",
        )
        self.assertEqual(
            live_day.get_all_data()["timestamp"].max().isoformat(),
            "2026-01-07T23:45:00",
        )
        live_meter = VirtualMeter("M001", live_day.get_meter_data("M001"))
        self.assertEqual(live_meter.measurement_interval_seconds, 900)

    def test_replay_bounds_require_naive_ordered_timestamps(self):
        with patch.dict(
            os.environ,
            {
                "REPLAY_START": "2026-01-07T00:00:00",
                "REPLAY_END": "2026-01-08T00:00:00",
            },
        ):
            self.assertEqual(
                replay_bounds_from_environment(),
                (
                    datetime(2026, 1, 7),
                    datetime(2026, 1, 8),
                ),
            )

        with self.assertRaises(ValueError):
            DataLoader(
                start="2026-01-08T00:00:00",
                end="2026-01-07T00:00:00",
            )

        with self.assertRaises(ValueError):
            DataLoader(
                start="2026-01-07T00:00:00Z",
                end="2026-01-08T00:00:00",
            )

    def test_virtual_meter_rejects_duplicate_or_overlapping_timestamps(self):
        readings = pd.DataFrame(
            {
                "timestamp": pd.to_datetime(
                    ["2026-01-07T00:00:00", "2026-01-07T00:00:00"]
                ),
                "interval_seconds": [900, 900],
            }
        )

        with self.assertRaises(ValueError):
            VirtualMeter("M001", readings)

    def test_virtual_meter_preserves_measurement_interval_in_payload(self):
        loader = DataLoader(
            start="2026-01-07T00:00:00",
            end="2026-01-08T00:00:00",
        )
        meter = VirtualMeter("M001", loader.get_meter_data("M001"))

        payload = meter.next_reading()

        self.assertIsNotNone(payload)
        self.assertEqual(payload["timestamp"], "2026-01-07T00:00:00")
        self.assertEqual(payload["interval_seconds"], 900)
        self.assertIsNotNone(payload["published_at"])


if __name__ == "__main__":
    unittest.main()
