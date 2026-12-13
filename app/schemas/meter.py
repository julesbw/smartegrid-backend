from pydantic import BaseModel, ConfigDict, Field


class Meter(BaseModel):

    model_config = ConfigDict(
        extra="forbid"
    )

    meter_id: str = Field(min_length=1)
    building_id: str = Field(min_length=1)
    building_type: str = Field(min_length=1)

    name: str | None = None