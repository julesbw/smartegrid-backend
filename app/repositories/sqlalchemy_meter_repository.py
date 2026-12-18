from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db.models import MeterRecord
from app.repositories.meter_repository import MeterRepository
from app.schemas.meter import Meter


class SQLAlchemyMeterRepository(MeterRepository):
    def __init__(self, sessions: async_sessionmaker):
        self.sessions = sessions

    @staticmethod
    def _to_schema(record: MeterRecord) -> Meter:
        # Keep the existing public Meter contract unchanged. Additional source
        # metadata remains available in the authoritative meters table.
        return Meter(
            meter_id=record.meter_id,
            building_id=record.building_id,
            building_type=record.building_type,
            name=record.name,
        )

    async def get_all(self) -> list[Meter]:
        async with self.sessions() as session:
            records = (
                await session.scalars(
                    select(MeterRecord).order_by(MeterRecord.meter_id)
                )
            ).all()
            return [self._to_schema(record) for record in records]

    async def get_by_id(self, meter_id: str) -> Meter | None:
        async with self.sessions() as session:
            record = await session.get(MeterRecord, meter_id)
            return self._to_schema(record) if record is not None else None
