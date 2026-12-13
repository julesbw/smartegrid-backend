
import asyncio
import logging

from concurrent.futures import Future

import paho.mqtt.client as mqtt

from pydantic import ValidationError

from app.schemas.telemetry import TelemetryReading
from app.services.telemetry_service import TelemetryService


logger = logging.getLogger(__name__)


class MQTTConsumer:

    TOPIC = "smartegrid/meters/+/telemetry"

    def __init__(
        self,
        service: TelemetryService,
        host: str = "127.0.0.1",
        port: int = 1883
    ):

        self.service = service
        self.host = host
        self.port = port

        self.loop: asyncio.AbstractEventLoop | None = None

        self.connected = False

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

            reading = TelemetryReading.model_validate_json(
                message.payload
            )

            topic_meter_id = message.topic.split("/")[2]

            if topic_meter_id != reading.meter_id:

                raise ValueError(
                    "Topic and payload meter IDs do not match"
                )

            if self.loop is None or self.loop.is_closed():

                logger.warning(
                    "Application event loop unavailable"
                )

                return

            future = asyncio.run_coroutine_threadsafe(
                self._process_reading(reading),
                self.loop
            )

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
    ):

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

        logger.info(
            "Stored reading: %s | %s | %.2f W",
            processed.meter_id,
            processed.timestamp,
            processed.power_w
        )

    @staticmethod
    def _handle_result(future: Future):

        try:

            future.result()

        except Exception:

            logger.exception(
                "Telemetry processing failed"
            )

    async def start(self):

        self.loop = asyncio.get_running_loop()

        self.client.connect_async(
            self.host,
            self.port,
            keepalive=60
        )

        self.client.loop_start()

        logger.info("MQTT consumer started")

    async def stop(self):

        self.client.disconnect()

        await asyncio.to_thread(
            self.client.loop_stop
        )

        self.connected = False
        self.loop = None

        logger.info("MQTT consumer stopped")
