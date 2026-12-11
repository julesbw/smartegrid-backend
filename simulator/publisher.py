
import json
import time
import random
import os

from datetime import datetime, timezone
import paho.mqtt.client as mqtt


MQTT_HOST = os.getenv("MQTT_HOST", "localhost")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))

METER_ID = "M001"
TOPIC = f"smartegrid/meters/{METER_ID}/telemetry"

PUBLISH_INTERVAL = 5


def generate_reading():
    voltage = round(random.uniform(220, 240), 2)
    current = round(random.uniform(1, 5), 3)
    power_factor = round(random.uniform(0.90, 1.0), 3)

    power = voltage * current * power_factor

    return {
        "schema_version": "1.0",
        "meter_id": METER_ID,
        "building_id": "B001",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "interval_seconds": PUBLISH_INTERVAL,
        "voltage_v": voltage,
        "current_a": current,
        "power_factor": power_factor,
        "power_w": round(power, 2),
        "energy_kwh": round(
            power * PUBLISH_INTERVAL / 3600000, 8
        )
    }


def main():
    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"simulator-{METER_ID}"
    )

    client.connect(MQTT_HOST, MQTT_PORT, 60)
    client.loop_start()

    print(f"[Publisher] Starting meter {METER_ID}")

    try:
        while True:
            reading = generate_reading()
            payload = json.dumps(reading)

            result = client.publish(TOPIC, payload, qos=1)
            result.wait_for_publish(timeout=10)

            if result.is_published():
                print(f"[Published] {payload}")
            else:
                print("[Warning] Publication not confirmed")

            time.sleep(PUBLISH_INTERVAL)

    except KeyboardInterrupt:
        print("\n[Publisher] Stopping simulation")

    finally:
        client.disconnect()
        client.loop_stop()


if __name__ == "__main__":
    main()
