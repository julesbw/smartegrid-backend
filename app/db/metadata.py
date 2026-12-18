import asyncio
import csv
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db.models import MeterRecord


def _read_meter_metadata(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as source:
        reader = csv.DictReader(source)
        required = {
            "meter_id",
            "building_id",
            "site_id",
            "building_type",
            "floor_area_m2",
            "year_built",
            "floor_count",
            "has_solar",
            "has_battery",
        }
        missing = required.difference(reader.fieldnames or ())
        if missing:
            raise ValueError(
                "Building metadata is missing columns: "
                + ", ".join(sorted(missing))
            )

        records = []
        seen_ids = set()
        for line_number, row in enumerate(reader, start=2):
            meter_id = row["meter_id"].strip()
            if not meter_id:
                raise ValueError(f"Empty meter_id on CSV line {line_number}")
            if meter_id in seen_ids:
                raise ValueError(f"Duplicate meter in metadata CSV: {meter_id}")
            seen_ids.add(meter_id)

            def parse_bool(column: str) -> bool:
                value = row[column].strip().lower()
                if value in {"1", "true", "yes"}:
                    return True
                if value in {"0", "false", "no"}:
                    return False
                raise ValueError(
                    f"Invalid {column} value for meter {meter_id}: {row[column]}"
                )

            records.append(
                {
                    "meter_id": meter_id,
                    "building_id": row["building_id"].strip(),
                    "site_id": row["site_id"].strip(),
                    "building_type": row["building_type"].strip(),
                    "floor_area_m2": float(row["floor_area_m2"]),
                    "year_built": int(row["year_built"]),
                    "floor_count": int(row["floor_count"]),
                    "has_solar": parse_bool("has_solar"),
                    "has_battery": parse_bool("has_battery"),
                    "name": (row.get("name") or "").strip() or None,
                }
            )
    return records


async def initialize_meter_metadata(
    sessions: async_sessionmaker,
    csv_path: Path,
) -> int:
    """Insert missing meter rows; skip exact matches and reject conflicts.

    The operation is repeatable. Existing rows with the same meter ID must
    match every metadata field; this prevents a changed CSV from silently
    rewriting metadata already associated with telemetry.
    """

    records = await asyncio.to_thread(_read_meter_metadata, csv_path)
    inserted = 0
    async with sessions() as session:
        async with session.begin():
            current = {
                record.meter_id: record
                for record in (await session.scalars(select(MeterRecord))).all()
            }
            for values in records:
                existing = current.get(values["meter_id"])
                if existing is not None:
                    mismatches = [
                        field
                        for field, value in values.items()
                        if getattr(existing, field) != value
                    ]
                    if mismatches:
                        raise ValueError(
                            f"Conflicting metadata for meter {values['meter_id']}: "
                            + ", ".join(mismatches)
                        )
                    continue
                session.add(MeterRecord(**values))
                inserted += 1
    return inserted
