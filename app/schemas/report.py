"""Request contract for on-demand PDF and CSV reports."""

from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.analytics.business.validation import validate_request_range


class ReportRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "meter_ids": ["M001"],
                    "start": "2026-01-01T00:00:00",
                    "end": "2026-01-02T00:00:00",
                    "format": "pdf",
                }
            ]
        },
    )

    meter_ids: list[str] = Field(
        min_length=1,
        max_length=10,
        description="1 to 10 distinct, known meter IDs.",
    )
    start: datetime = Field(
        description="Naive ISO 8601 inclusive lower boundary for the [start, end) range."
    )
    end: datetime = Field(
        description="Naive ISO 8601 exclusive upper boundary for the [start, end) range."
    )
    format: Literal["pdf", "csv"] = Field(
        description="Download format."
    )

    @field_validator("meter_ids")
    @classmethod
    def unique_meter_ids(cls, values: list[str]) -> list[str]:
        if any(not value.strip() for value in values):
            raise ValueError("Meter IDs must be non-empty strings")
        if len(set(values)) != len(values):
            raise ValueError("Duplicate meter IDs are not allowed")
        return values

    @model_validator(mode="after")
    def validate_time_range(self) -> Self:
        validate_request_range(self.start, self.end)
        return self
