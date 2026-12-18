from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import async_sessionmaker
from app.db.models import TelemetryRecord
from app.repositories.telemetry_repository import TelemetryRepository
from app.schemas.telemetry import TelemetryReading


class SQLAlchemyTelemetryRepository(TelemetryRepository):
    """Persistent implementation with per-operation AsyncSession instances."""

    def __init__(self, sessions: async_sessionmaker):
        self.sessions = sessions

    @staticmethod
    def _to_schema(record: TelemetryRecord) -> TelemetryReading:
        return TelemetryReading(
            **{
                field: getattr(record, field)
                for field in TelemetryReading.model_fields
            }
        )

    async def save(self, reading: TelemetryReading) -> bool:
        if reading.timestamp.utcoffset() is not None:
            raise ValueError(
                "Timezone-aware measurement timestamps are not supported yet"
            )

        bind = self.sessions.kw.get("bind")
        url = str(bind.url.drivername)
        if url == "sqlite+aiosqlite":
            insert = sqlite_insert
        elif url == "postgresql+asyncpg":
            insert = postgresql_insert
        else:
            raise RuntimeError(f"Unsupported database driver: {url}")

        statement = (
            insert(TelemetryRecord)
            .values(**reading.model_dump())
            .on_conflict_do_nothing(index_elements=["meter_id", "timestamp"])
        )

        # The unique key remains the authority under concurrent inserts.
        # The targeted conflict clause suppresses only that duplicate; other
        # integrity failures still propagate to the caller.
        async with self.sessions() as session:
            async with session.begin():
                result = await session.execute(statement)
                return result.rowcount == 1

    async def exists(self, meter_id: str, timestamp: datetime) -> bool:
        if timestamp.utcoffset() is not None:
            raise ValueError(
                "Timezone-aware measurement timestamps are not supported yet"
            )
        async with self.sessions() as session:
            result = await session.scalar(
                select(
                    select(TelemetryRecord.id)
                    .where(
                        TelemetryRecord.meter_id == meter_id,
                        TelemetryRecord.timestamp == timestamp,
                    )
                    .exists()
                )
            )
            return bool(result)

    async def get_latest(self, meter_id: str) -> TelemetryReading | None:
        async with self.sessions() as session:
            record = await session.scalar(
                select(TelemetryRecord)
                .where(TelemetryRecord.meter_id == meter_id)
                .order_by(TelemetryRecord.timestamp.desc())
                .limit(1)
            )
            return self._to_schema(record) if record is not None else None

    async def get_all_latest(self) -> list[TelemetryReading]:
        latest_rank = func.row_number().over(
            partition_by=TelemetryRecord.meter_id,
            order_by=TelemetryRecord.timestamp.desc(),
        ).label("latest_rank")
        ranked = select(TelemetryRecord.id.label("id"), latest_rank).subquery()
        statement = (
            select(TelemetryRecord)
            .join(
                ranked,
                TelemetryRecord.id == ranked.c.id,
            )
            .where(ranked.c.latest_rank == 1)
            .order_by(TelemetryRecord.meter_id)
        )
        async with self.sessions() as session:
            records = (await session.scalars(statement)).all()
            return [self._to_schema(record) for record in records]

    @staticmethod
    def _filters(meter_id: str | None, start: datetime | None, end: datetime | None):
        filters = []
        if meter_id is not None:
            filters.append(TelemetryRecord.meter_id == meter_id)
        if start is not None:
            filters.append(TelemetryRecord.timestamp >= start)
        if end is not None:
            filters.append(TelemetryRecord.timestamp < end)
        return filters

    @staticmethod
    def _validate_naive_filters(
        start: datetime | None, end: datetime | None
    ) -> None:
        if any(
            value is not None and value.utcoffset() is not None
            for value in (start, end)
        ):
            raise ValueError(
                "Timezone-aware filters are not supported yet"
            )

    @staticmethod
    def _validate_range(start: datetime | None, end: datetime | None) -> None:
        SQLAlchemyTelemetryRepository._validate_naive_filters(start, end)
        if start is not None and end is not None and start >= end:
            raise ValueError("Invalid time range")

    async def get_readings(
        self,
        meter_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[TelemetryReading]:
        if limit <= 0 or offset < 0:
            raise ValueError("Invalid pagination")
        self._validate_range(start, end)
        statement = (
            select(TelemetryRecord)
            .where(*self._filters(meter_id, start, end))
            .order_by(TelemetryRecord.timestamp, TelemetryRecord.meter_id)
            .limit(limit)
            .offset(offset)
        )
        async with self.sessions() as session:
            records = (await session.scalars(statement)).all()
            return [self._to_schema(record) for record in records]

    async def count(
        self,
        meter_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> int:
        self._validate_naive_filters(start, end)
        async with self.sessions() as session:
            result = await session.scalar(
                select(func.count(TelemetryRecord.id)).where(
                    *self._filters(meter_id, start, end)
                )
            )
            return int(result or 0)

    async def get_all_readings(
        self,
        meter_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[TelemetryReading]:
        self._validate_range(start, end)
        statement = (
            select(TelemetryRecord)
            .where(*self._filters(meter_id, start, end))
            .order_by(TelemetryRecord.timestamp, TelemetryRecord.meter_id)
        )
        async with self.sessions() as session:
            records = (await session.scalars(statement)).all()
            return [self._to_schema(record) for record in records]
