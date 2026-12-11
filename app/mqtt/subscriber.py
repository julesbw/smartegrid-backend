
import json
import os

import paho.mqtt.client as mqtt


MQTT_HOST = os.getenv("MQTT_HOST", "localhost")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))

TOPIC = "smartegrid/meters/+/telemetry"


def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code == 0:
        print("[Subscriber] Connected to MQTT broker")
        client.subscribe(TOPIC, qos=1)
        print(f"[Subscriber] Listening to {TOPIC}")
    else:
        print(f"[Error] Connection failed: {reason_code}")


def on_message(client, userdata, message):
    try:
        payload = json.loads(
            message.payload.decode("utf-8")
        )

        print("\n[Telemetry received]")
        print(f"Topic: {message.topic}")
        print(json.dumps(payload, indent=4))

    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        print(f"[Error] Invalid payload: {error}")


def main():
    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id="smartegrid-backend"
    )

    client.on_connect = on_connect
    client.on_message = on_message

    client.connect(MQTT_HOST, MQTT_PORT, 60)

    try:
        client.loop_forever()
    except KeyboardInterrupt:
        print("\n[Subscriber] Stopping")
    finally:
        client.disconnect()


if __name__ == "__main__":
    main()
