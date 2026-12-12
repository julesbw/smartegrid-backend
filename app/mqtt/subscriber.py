
import os
import logging

import paho.mqtt.client as mqtt

from pydantic import ValidationError

from app.schemas.telemetry import TelemetryReading


MQTT_HOST = os.getenv("MQTT_HOST", "127.0.0.1")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))

TOPIC = "smartegrid/meters/+/telemetry"


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger(__name__)


def on_connect(
    client, userdata, flags,
    reason_code, properties
):

    if reason_code == 0:
        logger.info("Connected to MQTT broker")
        client.subscribe(TOPIC, qos=1)
        logger.info("Listening to %s", TOPIC)

    else:
        logger.error(
            "Connection rejected: %s",
            reason_code
        )


def on_message(client, userdata, message):

    try:

        reading = TelemetryReading.model_validate_json(
            message.payload
        )

        topic_meter_id = message.topic.split("/")[2]

        if topic_meter_id != reading.meter_id:
            raise ValueError(
                "Meter ID does not match MQTT topic"
            )

        logger.info(
            "[VALID] %s | %s | %.2f W | %.5f kWh",
            reading.meter_id,
            reading.timestamp.isoformat(),
            reading.power_w,
            reading.energy_kwh
        )

    except ValidationError as error:

        logger.warning(
            "[INVALID] Topic: %s | %s",
            message.topic,
            error
        )

    except ValueError as error:

        logger.warning(
            "[REJECTED] %s",
            error
        )


def main():

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id="smartegrid-backend"
    )

    client.on_connect = on_connect
    client.on_message = on_message

    try:

        client.connect(
            MQTT_HOST,
            MQTT_PORT,
            keepalive=60
        )

        client.loop_forever()

    except KeyboardInterrupt:

        logger.info("Subscriber stopped by user")

    except OSError as error:

        logger.error(
            "MQTT connection failed: %s",
            error
        )

    finally:

        client.disconnect()


if __name__ == "__main__":
    main()
