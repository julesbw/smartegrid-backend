import asyncio
import unittest

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import WebSocketDisconnect

import app.main as main_module

from app.main import app
from app.schemas.processed_reading import ProcessedReading
from app.schemas.events import TelemetryUpdatedEvent
from app.repositories.telemetry_repository import (
    InMemoryTelemetryRepository
)
from app.websocket.manager import ConnectionManager
from app.websocket.router import (
    CLOSE_CODE_SLOW_OR_SHUTTING_DOWN,
    live_telemetry,
    send_messages
)
from app.websocket.router import router as websocket_router


def create_event() -> TelemetryUpdatedEvent:

    return TelemetryUpdatedEvent(
        data=[
            ProcessedReading(
                meter_id="M001",
                building_type="Home",
                timestamp="2026-01-01T00:00:00",
                interval_seconds=900,
                power_w=314.47,
                energy_kwh=0.07862,
                solar_generation_kwh=0.0
            )
        ]
    )


class FakeWebSocket:

    def __init__(
        self,
        manager: ConnectionManager
    ):

        self.app = SimpleNamespace(
            state=SimpleNamespace(
                connection_manager=manager
            )
        )

        self.accepted = asyncio.Event()
        self.release_receiver = asyncio.Event()
        self.message_sent = asyncio.Event()
        self.sent_messages: list[str] = []
        self.closed: tuple[int, str | None] | None = None
        self.block_sends = False
        self.release_sender = asyncio.Event()

    async def accept(self):

        self.accepted.set()

    async def send_text(self, message: str):

        if self.block_sends:

            await self.release_sender.wait()

        self.sent_messages.append(message)
        self.message_sent.set()

    async def receive_text(self):

        await self.release_receiver.wait()

        raise WebSocketDisconnect(code=1000)

    async def close(
        self,
        code: int,
        reason: str | None = None
    ):

        self.closed = (code, reason)


class FakeMeterRepository:

    async def get_all(self):

        return []


class FakeConsumer:

    instance = None

    def __init__(
        self,
        service,
        connection_manager,
        host,
        port
    ):

        self.service = service
        self.connection_manager = connection_manager
        self.host = host
        self.port = port
        self.started = False
        self.stopped = False

        FakeConsumer.instance = self

    async def start(self):

        self.started = True

    async def stop(self):

        self.stopped = True


class TestWebSocketRouter(unittest.IsolatedAsyncioTestCase):

    async def test_lifespan_initializes_and_cleans_up_manager(self):

        telemetry_repository = (
            InMemoryTelemetryRepository()
        )

        class FakeDatabase:
            sessions = object()

            async def dispose(self):
                return None

        with patch.object(
            main_module,
            "create_database",
            return_value=FakeDatabase()
        ), patch.object(
            main_module,
            "require_migrated_schema",
            new_callable=AsyncMock
        ), patch.object(
            main_module,
            "initialize_meter_metadata",
            new_callable=AsyncMock
        ), patch.object(
            main_module,
            "SQLAlchemyMeterRepository",
            return_value=FakeMeterRepository()
        ), patch.object(
            main_module,
            "SQLAlchemyTelemetryRepository",
            return_value=telemetry_repository
        ), patch.object(
            main_module,
            "MQTTConsumer",
            FakeConsumer
        ):

            async with main_module.lifespan(app):

                manager = app.state.connection_manager
                _, queue = manager.connect()

                self.assertIs(
                    FakeConsumer.instance.connection_manager,
                    manager
                )
                self.assertTrue(
                    FakeConsumer.instance.started
                )
                self.assertEqual(
                    manager.active_connections,
                    1
                )

            self.assertTrue(
                FakeConsumer.instance.stopped
            )
            self.assertEqual(
                manager.active_connections,
                0
            )
            self.assertIsNone(queue.get_nowait())

    async def test_endpoint_connects_and_cleans_up(self):

        manager = ConnectionManager()
        websocket = FakeWebSocket(manager)

        task = asyncio.create_task(
            live_telemetry(websocket)
        )

        await asyncio.wait_for(
            websocket.accepted.wait(),
            timeout=1
        )

        self.assertEqual(manager.active_connections, 1)

        manager.broadcast(create_event())

        await asyncio.wait_for(
            websocket.message_sent.wait(),
            timeout=1
        )

        websocket.release_receiver.set()

        await asyncio.wait_for(task, timeout=1)

        self.assertEqual(manager.active_connections, 0)
        self.assertEqual(len(websocket.sent_messages), 1)

    async def test_manager_shutdown_closes_endpoint(self):

        manager = ConnectionManager()
        websocket = FakeWebSocket(manager)

        task = asyncio.create_task(
            live_telemetry(websocket)
        )

        await asyncio.wait_for(
            websocket.accepted.wait(),
            timeout=1
        )

        manager.close_all()

        await asyncio.wait_for(task, timeout=1)

        self.assertEqual(manager.active_connections, 0)
        self.assertIsNotNone(websocket.closed)
        self.assertEqual(
            websocket.closed[0],
            CLOSE_CODE_SLOW_OR_SHUTTING_DOWN
        )

    async def test_sender_has_bounded_send_timeout(self):

        manager = ConnectionManager()
        websocket = FakeWebSocket(manager)
        websocket.block_sends = True
        queue = asyncio.Queue()
        queue.put_nowait("{}")

        with self.assertRaises(TimeoutError):

            await send_messages(
                websocket,
                queue,
                send_timeout=0.01
            )

    def test_websocket_router_is_not_under_api_prefix(self):

        websocket_paths = [
            route.path
            for route in websocket_router.routes
            if getattr(route, "path", None) == "/ws/live"
        ]

        included_routers = [
            route
            for route in app.routes
            if getattr(route, "original_router", None)
            is websocket_router
        ]

        self.assertEqual(websocket_paths, ["/ws/live"])
        self.assertEqual(len(included_routers), 1)

    def test_existing_rest_routes_remain_registered(self):

        paths = app.openapi()["paths"]

        for path in [
            "/api/v1/meters",
            "/api/v1/meters/{meter_id}",
            "/api/v1/meters/latest",
            "/api/v1/readings",
            "/api/v1/summary",
            "/health"
        ]:

            self.assertIn(path, paths)


if __name__ == "__main__":

    unittest.main()
