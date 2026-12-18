import asyncio
from datetime import datetime
from pathlib import Path
from typing import Literal

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.api.dependencies import get_meter_repository, get_telemetry_repository
from app.core.config import DATA_DIR
from app.services.analysis import analyze

router = APIRouter(tags=["Analytics"])


class Analysis(BaseModel):
    source: Literal["live", "demo"]
    reading_count: int
    energy: dict[str, float]
    energy_by_meter_kwh: dict[str, float]
    cost: dict[str, float]
    carbon: dict[str, float]
    anomaly_count: int
    alerts: list[dict]
    alert_summary: dict[str, int]
    recommendations: list[str]


@router.get("/dashboard", include_in_schema=False)
def dashboard():
    return FileResponse(Path(__file__).with_name("dashboard.html"))


@router.get("/analysis", response_model=Analysis)
async def analysis(
    source: Literal["live", "demo"] = "live",
    meter_id: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    meters=Depends(get_meter_repository),
    telemetry=Depends(get_telemetry_repository),
):
    if any(t is not None and t.tzinfo for t in (start, end)):
        raise HTTPException(400, "Use timezone-naive UTC filters")
    if start and end and start >= end:
        raise HTTPException(400, "Invalid time range")
    if meter_id is not None and await meters.get_by_id(meter_id) is None:
        raise HTTPException(404, "Unknown meter")
    demo = source == "demo"
    readings = [] if demo else await telemetry.get_all_readings(
        meter_id=meter_id, start=start, end=end
    )

    def compute():
        if demo:
            data = pd.read_csv(DATA_DIR / "energy_readings_7d.csv", parse_dates=["timestamp"])
            if meter_id is not None:
                data = data[data.meter_id == meter_id]
            if start:
                data = data[data.timestamp >= start]
            if end:
                data = data[data.timestamp < end]
        else:
            data = pd.DataFrame([r.model_dump(exclude={"published_at"}) for r in readings])
        if data.empty:
            raise HTTPException(404, "No readings for this selection")
        return {"source": source, **analyze(data, recorded=demo)}

    try:
        return await asyncio.to_thread(compute)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
