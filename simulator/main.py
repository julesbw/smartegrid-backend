
import os
import time

from app.contracts.intervals import (
    DEFAULT_SIMULATOR_PUBLISH_INTERVAL_SECONDS
)

from simulator.data_loader import DataLoader
from simulator.meter import VirtualMeter
from simulator.publisher import MQTTPublisher


SIMULATOR_PUBLISH_INTERVAL_SECONDS = float(
    os.getenv(
        "PUBLISH_INTERVAL",
        str(DEFAULT_SIMULATOR_PUBLISH_INTERVAL_SECONDS)
    )
)

# Backwards-compatible name. This is wall-clock MQTT cadence, not a reading
# measurement interval.
PUBLISH_INTERVAL = SIMULATOR_PUBLISH_INTERVAL_SECONDS


def main():

    if SIMULATOR_PUBLISH_INTERVAL_SECONDS <= 0:
        raise ValueError(
            "PUBLISH_INTERVAL must be positive"
        )

    print("=" * 50)
    print("       SmartEGrid IoT Simulator")
    print("=" * 50)

    # Load dataset
    loader = DataLoader()

    # Initialize virtual meters
    meters = [
        VirtualMeter(
            meter_id=meter_id,
            readings=loader.get_meter_data(meter_id)
        )
        for meter_id in loader.get_meter_ids()
    ]

    print(f"\n[Simulator] Initialized {len(meters)} meters")

    # Initialize MQTT publisher
    publisher = MQTTPublisher()

    cycle = 0
    total_published = 0

    try:

        publisher.connect()

        print(
            f"[Simulator] Publish interval: "
            f"{SIMULATOR_PUBLISH_INTERVAL_SECONDS} seconds"
        )

        print("[Simulator] Starting simulation")

        while not all(
            meter.is_finished() for meter in meters
        ):

            cycle_start = time.monotonic()
            cycle += 1

            print(f"\n{'=' * 50}")
            print(f"Simulation cycle: {cycle}")
            print(f"{'=' * 50}")

            for meter in meters:

                reading = meter.next_reading()

                if reading is None:
                    continue

                try:
                    publisher.publish(reading)
                except Exception:
                    # Restore the index if publication
                    # has not been confirmed.
                    meter.index -= 1
                    raise

                total_published += 1

                print(
                    f"[{meter.meter_id}] "
                    f"{reading['timestamp']} | "
                    f"{reading['power_w']:.2f} W | "
                    f"{reading['energy_kwh']:.5f} kWh"
                )

            if all(
                meter.is_finished() for meter in meters
            ):
                break

            elapsed = time.monotonic() - cycle_start

            time.sleep(
                max(
                    0,
                    SIMULATOR_PUBLISH_INTERVAL_SECONDS - elapsed
                )
            )

        print("\n[Simulator] Dataset replay completed")

    except KeyboardInterrupt:
        print("\n[Simulator] Interrupted by user")

    except Exception as error:
        print(f"\n[Simulator] Error: {error}")
        raise

    finally:

        publisher.disconnect()

        print("\n" + "=" * 50)
        print("Simulation summary")
        print("=" * 50)

        print(f"Cycles: {cycle}")
        print(f"Published readings: {total_published}")

        for meter in meters:
            status = meter.get_status()

            print(
                f"{meter.meter_id}: "
                f"{status['current_index']}/"
                f"{status['total_readings']} readings"
            )


if __name__ == "__main__":
    main()
