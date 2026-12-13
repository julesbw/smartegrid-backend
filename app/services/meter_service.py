
from app.repositories.meter_repository import MeterRepository

from app.schemas.meter import Meter
from app.schemas.responses import MeterListResponse


class MeterService:

    def __init__(self, repository: MeterRepository):

        self.repository = repository

    async def get_meters(self) -> MeterListResponse:

        meters = await self.repository.get_all()

        return MeterListResponse(
            count=len(meters),
            data=meters
        )

    async def get_meter(
        self,
        meter_id: str
    ) -> Meter | None:

        return await self.repository.get_by_id(
            meter_id
        )
