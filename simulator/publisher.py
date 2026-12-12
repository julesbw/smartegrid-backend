
import json
import os

from threading import Event

import paho.mqtt.client as mqtt


MQTT_HOST = os.getenv("MQTT_HOST", "127.0.0.1")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))


class MQTTPublisher:

    def __init__(
        self,
        host=MQTT_HOST,
        port=MQTT_PORT,
        client_id="smartegrid-simulator"
    ):
        self.host = host
        self.port = port

        self.connected = Event()

        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=client_id
        )

        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect

    def _on_connect(
        self, client, userdata, flags,
        reason_code, properties
    ):
        if reason_code == 0:
            self.connected.set()
            print("[MQTT] Connected to broker")
        else:
            print(f"[MQTT] Connection rejected: {reason_code}")

    def _on_disconnect(
        self, client, userdata, flags,
        reason_code, properties
    ):
        self.connected.clear()
        print(f"[MQTT] Disconnected: {reason_code}")

    def connect(self):

        self.client.connect(
            self.host,
            self.port,
            keepalive=60
        )

        self.client.loop_start()

        if not self.connected.wait(timeout=10):
            self.disconnect()
            raise ConnectionError(
                "MQTT connection timeout"
            )

    def publish(self, reading):

        if not self.connected.wait(timeout=10):
            raise ConnectionError(
                "MQTT broker is not available"
            )

        meter_id = reading["meter_id"]

        topic = (
            f"smartegrid/meters/{meter_id}/telemetry"
        )

        payload = json.dumps(
            reading,
            allow_nan=False
        )

        result = self.client.publish(
            topic,
            payload,
            qos=1,
            retain=False
        )

        if result.rc != mqtt.MQTT_ERR_SUCCESS:
            raise ConnectionError(
                f"Publication failed: {result.rc}"
            )

        result.wait_for_publish(timeout=10)

        if not result.is_published():
            raise TimeoutError(
                f"Publication not confirmed for {meter_id}"
            )

        return True

    def disconnect(self):
        self.client.disconnect()
        self.client.loop_stop()
        self.connected.clear()
