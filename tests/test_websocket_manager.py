import asyncio
import json
import unittest

from app.schemas.events import TelemetryUpdatedEvent
from app.schemas.processed_reading import ProcessedReading
from app.websocket.manager import ConnectionManager


def create_event(
    meter_id: str = "M001",
    minute: int = 0
) -> TelemetryUpdatedEvent:

    return TelemetryUpdatedEvent(
        data=[
            ProcessedReading(
                meter_id=meter_id,
                building_type="Home",
                timestamp=(
                    f"2026-01-01T00:{minute:02d}:00"
                ),
                interval_seconds=900,
                power_w=314.47,
                energy_kwh=0.07862,
                solar_generation_kwh=0.0,
                tariff_band=None,
                estimated_cost_eur=None,
                grid_emissions_kg_co2e=None,
                anomaly=None,
                anomaly_type=None
            )
        ]
    )


class TestConnectionManager(unittest.TestCase):

    def test_client_registration(self):

        manager = ConnectionManager()

        connection_id, queue = manager.connect()

        self.assertTrue(connection_id)
        self.assertIsInstance(queue, asyncio.Queue)
        self.assertEqual(queue.maxsize, 256)
        self.assertEqual(manager.active_connections, 1)

    def test_client_disconnection(self):

        manager = ConnectionManager()
        connection_id, _ = manager.connect()

        manager.disconnect(connection_id)

        self.assertEqual(manager.active_connections, 0)

    def test_event_broadcasting(self):

        manager = ConnectionManager()
        _, queue = manager.connect()
        event = create_event()

        manager.broadcast(event)

        message = queue.get_nowait()
        decoded = json.loads(message)

        self.assertEqual(decoded["type"], "telemetry.updated")
        self.assertEqual(decoded["version"], "1.0")
        self.assertEqual(decoded["data"][0]["meter_id"], "M001")

    def test_multiple_clients_receive_independent_queues(self):

        manager = ConnectionManager()
        _, first_queue = manager.connect()
        _, second_queue = manager.connect()

        manager.broadcast(create_event(meter_id="M001"))

        self.assertEqual(first_queue.qsize(), 1)
        self.assertEqual(second_queue.qsize(), 1)
        self.assertEqual(
            json.loads(first_queue.get_nowait())["data"][0]["meter_id"],
            "M001"
        )
        self.assertEqual(
            json.loads(second_queue.get_nowait())["data"][0]["meter_id"],
            "M001"
        )

    def test_slow_client_does_not_block_other_clients(self):

        manager = ConnectionManager(max_queue_size=2)
        _, slow_queue = manager.connect()
        _, active_queue = manager.connect()

        manager.broadcast(create_event(minute=0))
        active_queue.get_nowait()

        manager.broadcast(create_event(minute=15))
        active_queue.get_nowait()

        manager.broadcast(create_event(minute=30))

        self.assertEqual(manager.active_connections, 1)
        self.assertIsNone(slow_queue.get_nowait())
        self.assertEqual(active_queue.qsize(), 1)
        self.assertEqual(
            json.loads(active_queue.get_nowait())["data"][0]["timestamp"],
            "2026-01-01T00:30:00"
        )

    def test_broadcast_without_connected_clients(self):

        manager = ConnectionManager()

        manager.broadcast(create_event())

        self.assertEqual(manager.active_connections, 0)

    def test_event_ordering(self):

        manager = ConnectionManager()
        _, queue = manager.connect()

        for minute in [0, 15, 30]:

            manager.broadcast(
                create_event(minute=minute)
            )

        timestamps = [
            json.loads(queue.get_nowait())["data"][0]["timestamp"]
            for _ in range(3)
        ]

        self.assertEqual(
            timestamps,
            [
                "2026-01-01T00:00:00",
                "2026-01-01T00:15:00",
                "2026-01-01T00:30:00"
            ]
        )

    def test_slow_client_queue_overflow_disconnects_client(self):

        manager = ConnectionManager(max_queue_size=2)
        connection_id, queue = manager.connect()

        manager.broadcast(create_event(minute=0))
        manager.broadcast(create_event(minute=15))
        manager.broadcast(create_event(minute=30))

        self.assertEqual(manager.active_connections, 0)
        self.assertIsNone(queue.get_nowait())
        self.assertNotIn(connection_id, manager._connections)

    def test_close_all_connections(self):

        manager = ConnectionManager()
        _, first_queue = manager.connect()
        _, second_queue = manager.connect()

        manager.broadcast(create_event())
        manager.close_all()

        self.assertEqual(manager.active_connections, 0)
        self.assertIsNone(first_queue.get_nowait())
        self.assertIsNone(second_queue.get_nowait())


if __name__ == "__main__":

    unittest.main()
