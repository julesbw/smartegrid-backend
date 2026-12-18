
from datetime import datetime
from pathlib import Path

import pandas as pd


BASE_DIR = Path(__file__).resolve().parents[1]
DATA_PATH = BASE_DIR / "data" / "energy_readings_7d.csv"


class DataLoader:

    def __init__(
        self,
        path=DATA_PATH,
        start: datetime | str | None = None,
        end: datetime | str | None = None,
    ):
        self.path = Path(path)
        self.start = self._parse_bound(start, "start")
        self.end = self._parse_bound(end, "end")

        if self.start is not None and self.end is not None and self.start >= self.end:
            raise ValueError("Replay end must be after replay start")

        self.data = self._load()

    @staticmethod
    def _parse_bound(value, name):
        if value is None or value == "":
            return None

        if isinstance(value, datetime):
            parsed = value
        elif isinstance(value, str):
            try:
                parsed = datetime.fromisoformat(value)
            except ValueError as error:
                raise ValueError(
                    f"Replay {name} must be an ISO-8601 timestamp"
                ) from error
        else:
            raise TypeError(f"Replay {name} must be a datetime or string")

        if parsed.utcoffset() is not None:
            raise ValueError(
                f"Replay {name} must be timezone-naive"
            )

        return parsed

    def _load(self):
        if not self.path.is_file():
            raise FileNotFoundError(
                f"Dataset not found: {self.path}"
            )

        df = pd.read_csv(self.path)

        df["timestamp"] = pd.to_datetime(
            df["timestamp"],
            errors="raise"
        )

        if self.start is not None:
            df = df[df["timestamp"] >= pd.Timestamp(self.start)]

        if self.end is not None:
            df = df[df["timestamp"] < pd.Timestamp(self.end)]

        if df.empty:
            raise ValueError("Replay window contains no readings")

        df = df.sort_values(
            ["meter_id", "timestamp"]
        ).reset_index(drop=True)

        print(f"[DataLoader] Loaded {len(df)} readings")
        print(
            f"[DataLoader] Found "
            f"{df['meter_id'].nunique()} meters"
        )

        return df

    def get_meter_ids(self):
        return sorted(
            self.data["meter_id"].unique().tolist()
        )

    def get_meter_data(self, meter_id):
        return self.data[
            self.data["meter_id"] == meter_id
        ].copy().reset_index(drop=True)

    def get_all_data(self):
        return self.data.copy()

    def get_summary(self):
        return {
            "total_readings": len(self.data),
            "total_meters": self.data["meter_id"].nunique(),
            "start_date": str(self.data["timestamp"].min()),
            "end_date": str(self.data["timestamp"].max())
        }


if __name__ == "__main__":
    loader = DataLoader()

    print("\nDataset summary:")
    print(loader.get_summary())

    print("\nAvailable meters:")

    for meter_id in loader.get_meter_ids():
        readings = loader.get_meter_data(meter_id)

        print(
            f"{meter_id}: {len(readings)} readings"
        )
