import asyncio
import unittest

from datetime import datetime, timezone
from types import SimpleNamespace

from app.core.config import BUILDING_METADATA_PATH
from app.mqtt.consumer import MQTTConsumer
from app.repositories.meter_repository import CsvMeterRepository
from app.repositories.telemetry_repository import (
    InMemoryTelemetryRepository
)
from app.schemas.events import TelemetryUpdatedEvent
from app.services.telemetry_service import TelemetryService
from app.websocket.manager import ConnectionManager

from tests.test_telemetry_repository import create_reading


class TestMQTTConsumer(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):

        self.manager = ConnectionManager()
        _, self.queue = self.manager.connect()

        self.telemetry_repository = (
            InMemoryTelemetryRepository()
        )

        self.meter_repository = CsvMeterRepository(
            BUILDING_METADATA_PATH
        )

        self.service = TelemetryService(
            telemetry_repository=self.telemetry_repository,
            meter_repository=self.meter_repository
        )

        self.consumer = MQTTConsumer(
            service=self.service,
            connection_manager=self.manager
        )

    async def _get_event(self) -> TelemetryUpdatedEvent:

        message = await asyncio.wait_for(
            self.queue.get(),
            timeout=1
        )

        return TelemetryUpdatedEvent.model_validate_json(
            message
        )

    async def test_successful_processing_publishes_event(self):

        reading = create_reading()

        await self.consumer._process_reading(reading)

        event = await self._get_event()

        self.assertEqual(event.type, "telemetry.updated")
        self.assertEqual(event.version, "1.0")
        self.assertEqual(len(event.data), 1)
        self.assertEqual(event.data[0].meter_id, "M001")
        self.assertEqual(event.data[0].building_type, "Home")

    async def test_duplicate_processing_does_not_publish_event(self):

        reading = create_reading()

        await self.consumer._process_reading(reading)
        await self._get_event()

        await self.consumer._process_reading(reading)

        self.assertTrue(self.queue.empty())

    async def test_concurrent_duplicate_processing_publishes_once(self):

        reading = create_reading()

        await asyncio.gather(
            self.consumer._process_reading(reading),
            self.consumer._process_reading(reading)
        )

        event = await self._get_event()

        self.assertEqual(event.data[0].meter_id, "M001")
        self.assertTrue(self.queue.empty())

    async def test_invalid_reading_does_not_publish_event(self):

        reading = create_reading(meter_id="M999")

        with self.assertRaises(ValueError):

            await self.consumer._process_reading(reading)

        self.assertTrue(self.queue.empty())

    async def test_timezone_aware_reading_is_rejected(self):

        reading = create_reading()
        reading.timestamp = datetime(
            2026,
            1,
            1,
            tzinfo=timezone.utc
        )

        with self.assertRaises(ValueError):

            await self.consumer._process_reading(reading)

        self.assertTrue(self.queue.empty())

    async def test_out_of_order_reading_does_not_replace_latest(self):

        newer = create_reading(
            timestamp="2026-01-01T00:15:00"
        )

        older = create_reading(
            timestamp="2026-01-01T00:00:00"
        )

        await self.consumer._process_reading(newer)
        await self.consumer._process_reading(older)

        first_event = await self._get_event()
        second_event = await self._get_event()
        latest = await self.service.get_latest("M001")

        self.assertEqual(
            first_event.data[0].timestamp,
            newer.timestamp
        )
        self.assertEqual(
            second_event.data[0].timestamp,
            older.timestamp
        )
        self.assertIsNotNone(latest)
        self.assertEqual(latest.timestamp, newer.timestamp)

    async def test_mqtt_callback_schedules_processing_on_event_loop(self):

        self.consumer.loop = asyncio.get_running_loop()

        reading = create_reading()
        message = SimpleNamespace(
            topic="smartegrid/meters/M001/telemetry",
            payload=reading.model_dump_json().encode()
        )

        await asyncio.to_thread(
            self.consumer._on_message,
            None,
            None,
            message
        )

        event = await self._get_event()

        self.assertEqual(event.data[0].meter_id, "M001")

        await asyncio.sleep(0)

        with self.consumer._pending_lock:

            self.assertEqual(
                len(self.consumer._pending_futures),
                0
            )

    async def test_stop_cancels_pending_ingestion(self):

        started = asyncio.Event()
        release = asyncio.Event()

        async def ingest(_reading):

            started.set()
            await release.wait()
            return None

        blocking_service = SimpleNamespace(
            ingest=ingest
        )

        consumer = MQTTConsumer(
            service=blocking_service,
            connection_manager=self.manager,
            shutdown_timeout=0.01
        )

        consumer.loop = asyncio.get_running_loop()

        reading = create_reading()
        message = SimpleNamespace(
            topic="smartegrid/meters/M001/telemetry",
            payload=reading.model_dump_json().encode()
        )

        await asyncio.to_thread(
            consumer._on_message,
            None,
            None,
            message
        )

        await asyncio.wait_for(started.wait(), timeout=1)

        await consumer.stop()

        with consumer._pending_lock:

            self.assertEqual(
                len(consumer._pending_futures),
                0
            )


if __name__ == "__main__":

    unittest.main()
