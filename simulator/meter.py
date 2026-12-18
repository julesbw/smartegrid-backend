
from datetime import datetime, timezone

import pandas as pd


class VirtualMeter:

    def __init__(
        self,
        meter_id,
        readings,
        measurement_interval_seconds=None
    ):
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

        inferred_interval = (
            self._infer_measurement_interval_seconds()
        )

        if measurement_interval_seconds is not None:

            if measurement_interval_seconds <= 0:
                raise ValueError(
                    "Measurement interval must be positive"
                )

            if measurement_interval_seconds != inferred_interval:
                raise ValueError(
                    "Configured measurement interval does not match "
                    "the source timestamps"
                )

        self.measurement_interval_seconds = inferred_interval

    def _infer_measurement_interval_seconds(self):

        declared_intervals = []

        if "interval_seconds" in self.readings.columns:

            declared_intervals = (
                pd.to_numeric(
                    self.readings["interval_seconds"],
                    errors="raise"
                )
                .dropna()
                .tolist()
            )

            if not declared_intervals:
                raise ValueError(
                    "Source interval_seconds cannot be empty"
                )

        timestamps = pd.to_datetime(
            self.readings["timestamp"],
            errors="raise"
        ).sort_values()

        timestamp_intervals = (
            timestamps.diff()
            .dropna()
            .dt.total_seconds()
            .tolist()
        )

        for values, source in (
            (declared_intervals, "declared"),
            (timestamp_intervals, "timestamp")
        ):

            if not values:
                continue

            if any(
                value <= 0 or not float(value).is_integer()
                for value in values
            ):
                raise ValueError(
                    f"{source.capitalize()} measurement intervals "
                    "must be positive whole seconds"
                )

        declared_unique = {
            int(value) for value in declared_intervals
        }

        timestamp_unique = {
            int(value) for value in timestamp_intervals
        }

        if len(declared_unique) > 1:
            raise ValueError(
                "Source contains multiple measurement intervals"
            )

        if len(timestamp_unique) > 1:
            raise ValueError(
                "Source timestamps contain multiple measurement intervals"
            )

        if declared_unique and timestamp_unique:

            if declared_unique != timestamp_unique:
                raise ValueError(
                    "Declared measurement interval does not match "
                    "the source timestamps"
                )

        interval_values = declared_unique or timestamp_unique

        if not interval_values:
            raise ValueError(
                "At least two timestamps or a declared measurement "
                "interval are required"
            )

        return interval_values.pop()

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

            "interval_seconds": self.measurement_interval_seconds,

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
