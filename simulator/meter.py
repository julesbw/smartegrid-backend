
from datetime import datetime, timezone

import pandas as pd


class VirtualMeter:

    def __init__(self, meter_id, readings):
        self.meter_id = meter_id

        self.readings = readings.sort_values(
            "timestamp"
        ).reset_index(drop=True)

        self.index = 0
        self.active = True

        if self.readings.empty:
            raise ValueError(
                f"No readings found for {meter_id}"
            )

    def next_reading(self):

        if not self.active:
            return None

        if self.index >= len(self.readings):
            return None

        row = self.readings.iloc[self.index]

        payload = {
            "schema_version": "1.0",
            "meter_id": self.meter_id,
            "building_id": str(row["building_id"]),

            "timestamp": row["timestamp"].isoformat(),

            "published_at": datetime.now(
                timezone.utc
            ).isoformat(),

            "interval_seconds": 900,

            "voltage_v": float(row["voltage_v"]),
            "current_a": float(row["current_a"]),
            "power_factor": float(row["power_factor"]),
            "power_w": float(row["power_w"]),
            "energy_kwh": float(row["energy_kwh"]),

            "occupancy": int(row["occupancy"]),
            "temperature_c": float(row["temperature_c"]),

            "solar_generation_kwh": float(
                row["solar_generation_kwh"]
            ),

            "battery_charge_kwh": float(
                row["battery_charge_kwh"]
            ),

            "battery_discharge_kwh": float(
                row["battery_discharge_kwh"]
            ),

            "battery_soc_kwh": float(
                row["battery_soc_kwh"]
            ),

            "grid_import_kwh": float(
                row["grid_import_kwh"]
            ),

            "grid_export_kwh": float(
                row["grid_export_kwh"]
            )
        }

        self.index += 1

        return payload

    def pause(self):
        self.active = False

    def resume(self):
        self.active = True

    def reset(self):
        self.index = 0

    def is_finished(self):
        return self.index >= len(self.readings)

    def get_status(self):
        return {
            "meter_id": self.meter_id,
            "active": self.active,
            "current_index": self.index,
            "total_readings": len(self.readings),
            "remaining_readings": (
                len(self.readings) - self.index
            ),
            "finished": self.is_finished()
        }


if __name__ == "__main__":
    from simulator.data_loader import DataLoader
    import json

    loader = DataLoader()

    meter = VirtualMeter(
        meter_id="M001",
        readings=loader.get_meter_data("M001")
    )

    print("\nInitial meter status:")
    print(meter.get_status())

    for _ in range(3):
        reading = meter.next_reading()

        print("\nGenerated reading:")
        print(json.dumps(reading, indent=4))

    print("\nFinal meter status:")
    print(meter.get_status())
