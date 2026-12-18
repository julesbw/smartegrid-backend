
import asyncio
import logging
import threading

from concurrent.futures import (
    CancelledError,
    Future
)

import paho.mqtt.client as mqtt

from pydantic import ValidationError

from app.schemas.telemetry import TelemetryReading
from app.services.telemetry_service import TelemetryService

from app.schemas.events import TelemetryUpdatedEvent

from app.websocket.manager import ConnectionManager

logger = logging.getLogger(__name__)


class MQTTConsumer:

    TOPIC = "smartegrid/meters/+/telemetry"

    def __init__(
        self,
        service: TelemetryService,
        connection_manager: ConnectionManager,
        host: str = "127.0.0.1",
        port: int = 1883,
        shutdown_timeout: float = 5.0
    ):

        if shutdown_timeout <= 0:
            raise ValueError("Invalid shutdown timeout")

        self.service = service
        self.connection_manager = connection_manager
        self.host = host
        self.port = port
        self.shutdown_timeout = shutdown_timeout

        self.loop: asyncio.AbstractEventLoop | None = None

        self.connected = False
        self._started = False
        self._stopping = False

        self._pending_lock = threading.Lock()
        self._pending_futures: set[Future] = set()

        self.client = mqtt.Client(
            callback_api_version=(
                mqtt.CallbackAPIVersion.VERSION2
            ),
            client_id="smartegrid-api-consumer"
        )

        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

        self.client.reconnect_delay_set(
            min_delay=1,
            max_delay=30
        )

    def _on_connect(
        self,
        client,
        userdata,
        flags,
        reason_code,
        properties
    ):

        if reason_code.is_failure:

            logger.error(
                "MQTT connection failed: %s",
                reason_code
            )

            return

        self.connected = True

        client.subscribe(
            self.TOPIC,
            qos=1
        )

        logger.info(
            "MQTT connected. Subscribed to %s",
            self.TOPIC
        )

    def _on_disconnect(
        self,
        client,
        userdata,
        disconnect_flags,
        reason_code,
        properties
    ):

        self.connected = False

        logger.info(
            "MQTT disconnected: %s",
            reason_code
        )

    def _on_message(
        self,
        client,
        userdata,
        message
    ):

        try:

            # Keep the MQTT payload opaque until validation succeeds. The
            # validated TelemetryReading is the record passed downstream.
            raw_payload = message.payload

            reading = TelemetryReading.model_validate_json(
                raw_payload
            )

            topic_parts = message.topic.split("/")

            if len(topic_parts) < 3:

                raise ValueError(
                    "Invalid MQTT telemetry topic"
                )

            topic_meter_id = topic_parts[2]

            if topic_meter_id != reading.meter_id:

                raise ValueError(
                    "Topic and payload meter IDs do not match"
                )

            with self._pending_lock:

                loop = self.loop

                if (
                    self._stopping
                    or loop is None
                    or loop.is_closed()
                ):

                    logger.warning(
                        "Application event loop unavailable"
                    )

                    return

                coroutine = self._process_reading(
                    reading
                )

                try:

                    future = asyncio.run_coroutine_threadsafe(
                        coroutine,
                        loop
                    )

                except RuntimeError:

                    coroutine.close()

                    logger.warning(
                        "Application event loop unavailable"
                    )

                    return

                self._pending_futures.add(future)

            future.add_done_callback(
                self._handle_result
            )

        except (ValidationError, ValueError) as error:

            logger.warning(
                "Rejected MQTT message: %s",
                error
            )

    async def _process_reading(
        self,
        reading: TelemetryReading
    ) -> None:

        if reading.timestamp.utcoffset() is not None:

            raise ValueError(
                "Timezone-aware measurement timestamps "
                "are not supported yet"
            )

        processed = await self.service.ingest(
            reading
        )

        if processed is None:

            logger.info(
                "Duplicate reading ignored: %s %s",
                reading.meter_id,
                reading.timestamp
            )

            return

        event = TelemetryUpdatedEvent(
            data=[processed]
        )

        self.connection_manager.broadcast(
            event
        )

        logger.info(
            "Stored reading: %s | %s | %.2f W",
            processed.meter_id,
            processed.timestamp,
            processed.power_w
        )

    def _handle_result(
        self,
        future: Future
    ) -> None:

        try:

            future.result()

        except CancelledError:

            logger.debug(
                "Pending telemetry processing cancelled"
            )

        except ValueError as error:

            logger.warning(
                "Rejected telemetry reading: %s",
                error
            )

        except Exception:

            logger.exception(
                "Telemetry processing failed"
            )

        finally:

            with self._pending_lock:

                self._pending_futures.discard(
                    future
                )

    async def _wait_for_pending(self) -> None:

        with self._pending_lock:

            futures = tuple(
                self._pending_futures
            )

        if not futures:

            return

        wrapped = [
            asyncio.wrap_future(future)
            for future in futures
        ]

        try:

            await asyncio.wait_for(
                asyncio.gather(
                    *wrapped,
                    return_exceptions=True
                ),
                timeout=self.shutdown_timeout
            )

        except TimeoutError:

            logger.warning(
                "Cancelling pending telemetry processing "
                "during shutdown"
            )

            for future in futures:

                future.cancel()

            await asyncio.gather(
                *wrapped,
                return_exceptions=True
            )

    async def start(self):

        loop = asyncio.get_running_loop()

        with self._pending_lock:

            if self._started:

                return

            self.loop = loop
            self._stopping = False
            self._started = True

        try:

            self.client.connect_async(
                self.host,
                self.port,
                keepalive=60
            )

            self.client.loop_start()

        except Exception:

            with self._pending_lock:

                self._started = False
                self._stopping = True
                self.loop = None

            raise

        logger.info("MQTT consumer started")

    async def stop(self):

        with self._pending_lock:

            was_started = self._started
            self._stopping = True

        if was_started:

            try:

                self.client.disconnect()

            finally:

                await asyncio.to_thread(
                    self.client.loop_stop
                )

        await self._wait_for_pending()

        with self._pending_lock:

            self.connected = False
            self._started = False
            self.loop = None

        logger.info("MQTT consumer stopped")
